from __future__ import annotations

from fastapi import APIRouter, Depends, File, UploadFile, status
from sqlalchemy.orm import Session

from app.api.deps import require_admin
from app.core.database import get_db
from app.models import User
from app.schemas import DatasetUploadResponse
from app.services.dataset_service import save_and_validate_upload

router = APIRouter(prefix="/datasets", tags=["datasets"])


@router.post("/upload", response_model=DatasetUploadResponse, status_code=status.HTTP_201_CREATED)
async def upload_dataset(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    admin: User = Depends(require_admin),
) -> DatasetUploadResponse:
    dataset = await save_and_validate_upload(file=file, db=db, uploader=admin)
    return DatasetUploadResponse(
        id=dataset.id,
        filename=dataset.filename,
        size_bytes=dataset.size_bytes,
        row_count=dataset.row_count,
        child_ids=list(dataset.child_ids or []),
        status=dataset.status,
        validation_summary=dict(dataset.validation_summary or {}),
        created_at=dataset.created_at,
    )
