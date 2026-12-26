from __future__ import annotations

import os
import re
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
from fastapi import HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.core.config import get_settings, resolve_age_group
from app.ml.validator import validate_csv_columns, validate_dataframe
from app.models import Child, Dataset, User
from app.services.seed import ensure_default_baselines

ALLOWED_CSV_MIME_TYPES = {
    "text/csv",
    "application/csv",
    "application/vnd.ms-excel",
    "text/plain",
    "application/octet-stream",
    "",
}


def _safe_display_filename(raw_name: str) -> str:
    base = os.path.basename(raw_name or "upload.csv")
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", base).strip("._")
    if not cleaned.lower().endswith(".csv"):
        cleaned = f"{cleaned or 'upload'}.csv"
    return cleaned[:120]


def _resolve_safe_upload_path(storage_path: str) -> Path | None:
    upload_root = get_settings().upload_path.resolve()
    try:
        candidate = Path(storage_path).resolve()
        candidate.relative_to(upload_root)
        return candidate
    except (ValueError, OSError):
        return None


async def save_and_validate_upload(
    file: UploadFile,
    db: Session,
    uploader: User,
) -> Dataset:
    settings = get_settings()
    raw_filename = file.filename or ""
    if not raw_filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .csv files are accepted.",
        )

    content_type = (file.content_type or "").split(";")[0].strip().lower()
    if content_type not in ALLOWED_CSV_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file MIME type: {content_type}",
        )

    settings.upload_path.mkdir(parents=True, exist_ok=True)
    safe_name = _safe_display_filename(raw_filename)
    stored_name = f"{uuid.uuid4().hex}_{safe_name}"
    dest = (settings.upload_path / stored_name).resolve()

    max_bytes = settings.max_upload_bytes
    total_bytes = 0
    try:
        with dest.open("wb") as out:
            while True:
                chunk = await file.read(1024 * 1024)
                if not chunk:
                    break
                total_bytes += len(chunk)
                if total_bytes > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=f"File exceeds maximum allowed size of {settings.max_upload_size_mb} MB.",
                    )
                out.write(chunk)
    except HTTPException:
        if dest.exists():
            dest.unlink(missing_ok=True)
        raise
    except Exception as exc:
        if dest.exists():
            dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Failed to read uploaded file: {exc}",
        ) from exc

    if total_bytes == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV file is empty.",
        )

    # Validate header & contents
    try:
        header_df = pd.read_csv(dest, nrows=0)
        ok, missing_cols = validate_csv_columns(list(header_df.columns), require_labels=False)
        if not ok:
            dest.unlink(missing_ok=True)
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"CSV is missing required columns: {', '.join(missing_cols)}",
            )

        summary_total: dict[str, Any] = {
            "total_rows": 0,
            "valid_rows": 0,
            "band_not_worn_rows": 0,
            "missing_timestamp_rows": 0,
            "missing_vital_rows": 0,
            "missing_motion_rows": 0,
            "impossible_value_rows": 0,
            "gps_invalid_rows": 0,
            "impossible_counts_by_column": {},
            "child_ids": [],
        }
        seen_children: set[str] = set()
        child_ages: dict[str, int] = {}

        for chunk in pd.read_csv(dest, chunksize=50_000):
            cleaned, part = validate_dataframe(chunk)
            summary_total["total_rows"] += part["total_rows"]
            summary_total["valid_rows"] += part["valid_rows"]
            summary_total["band_not_worn_rows"] += part["band_not_worn_rows"]
            summary_total["missing_timestamp_rows"] += part["missing_timestamp_rows"]
            summary_total["missing_vital_rows"] += part["missing_vital_rows"]
            summary_total["missing_motion_rows"] += part["missing_motion_rows"]
            summary_total["impossible_value_rows"] += part["impossible_value_rows"]
            summary_total["gps_invalid_rows"] += part["gps_invalid_rows"]
            for k, v in part["impossible_counts_by_column"].items():
                summary_total["impossible_counts_by_column"][k] = (
                    summary_total["impossible_counts_by_column"].get(k, 0) + v
                )
            for cid in part["child_ids"]:
                seen_children.add(cid)
                if cid not in child_ages:
                    ages = cleaned.loc[cleaned["child_id"].astype(str) == cid, "age"].dropna()
                    if not ages.empty:
                        child_ages[cid] = int(round(float(ages.iloc[0])))

        child_ids = sorted(seen_children)
        summary_total["child_ids"] = child_ids
    except HTTPException:
        raise
    except Exception as exc:
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid CSV content: {exc}",
        ) from exc

    if summary_total["total_rows"] == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded CSV contains no data rows.",
        )

    # Ensure child profiles exist so replay/API can immediately reference them
    for cid in child_ids:
        existing_child = db.query(Child).filter(Child.id == cid).first()
        if existing_child is None:
            age = child_ages.get(cid, 7)
            child = Child(
                id=cid,
                owner_id=None,
                name=cid.replace("_", " ").title(),
                age=age,
                age_group=resolve_age_group(age),
            )
            db.add(child)
            db.flush()
            ensure_default_baselines(db, child)

    dataset = Dataset(
        filename=safe_name,
        storage_path=str(dest),
        size_bytes=total_bytes,
        row_count=summary_total["total_rows"],
        child_ids=child_ids,
        status="validated",
        validation_summary=summary_total,
        uploaded_by=uploader.id,
    )
    db.add(dataset)
    db.commit()
    db.refresh(dataset)
    return dataset


def delete_uploaded_files_for_child(db: Session, child_id: str) -> int:
    """Delete stored uploaded files belonging exclusively to `child_id`.

    For multi-child datasets, detach `child_id` from `child_ids` and remove
    the file if no children remain.
    """
    deleted_files = 0
    datasets = db.query(Dataset).all()
    for ds in datasets:
        cids = list(ds.child_ids or [])
        if child_id not in cids:
            continue
        remaining = [c for c in cids if c != child_id]
        if not remaining:
            safe_path = _resolve_safe_upload_path(ds.storage_path)
            if safe_path is not None and safe_path.exists():
                safe_path.unlink(missing_ok=True)
                deleted_files += 1
            db.delete(ds)
        else:
            ds.child_ids = remaining
            db.add(ds)
    db.flush()
    return deleted_files
