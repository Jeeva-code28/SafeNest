from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from app.core.config import load_safety_rules

REQUIRED_CSV_COLUMNS: tuple[str, ...] = (
    "child_id",
    "timestamp",
    "age",
    "heart_rate",
    "spo2",
    "skin_temp",
    "acc_mean",
    "acc_std",
    "acc_max",
    "jerk_max",
    "gyro_mean",
    "latitude",
    "longitude",
    "gps_valid",
    "activity",
    "sensor_contact",
    "label",
    "label_source",
)

# Columns required at minimum for uploaded CSVs (label/label_source optional if unlabeled live file)
CORE_SENSOR_COLUMNS: tuple[str, ...] = (
    "child_id",
    "timestamp",
    "age",
    "heart_rate",
    "spo2",
    "skin_temp",
    "acc_mean",
    "acc_std",
    "acc_max",
    "jerk_max",
    "gyro_mean",
    "latitude",
    "longitude",
    "gps_valid",
    "activity",
    "sensor_contact",
)

VITAL_COLUMNS: tuple[str, ...] = ("heart_rate", "spo2", "skin_temp")
MOTION_COLUMNS: tuple[str, ...] = ("acc_mean", "acc_std", "acc_max", "jerk_max", "gyro_mean")


def _to_bool_series(series: pd.Series) -> pd.Series:
    if series.dtype == bool:
        return series.fillna(False)
    lowered = series.astype(str).str.strip().str.lower()
    return lowered.isin({"1", "true", "yes", "y", "t", "1.0"})


def validate_csv_columns(columns: list[str], require_labels: bool = False) -> tuple[bool, list[str]]:
    required = REQUIRED_CSV_COLUMNS if require_labels else CORE_SENSOR_COLUMNS
    missing = [col for col in required if col not in columns]
    return len(missing) == 0, missing


def validate_dataframe(
    df: pd.DataFrame,
    rules: dict[str, Any] | None = None,
) -> tuple[pd.DataFrame, dict[str, Any]]:
    """Validate sensor rows for missing values, impossible values, and band not worn.

    Returns a cleaned copy with boolean columns:
      - `sensor_contact` (normalized bool)
      - `gps_valid` (normalized bool)
      - `band_not_worn` (bool)
      - `has_missing_vitals` (bool)
      - `has_impossible_value` (bool)
      - `is_valid` (bool: valid vitals/motion and band worn)
      - `quality_flags` (list[str] per row)
    and a JSON-serializable summary dict.
    """
    cfg = (rules or load_safety_rules())["validation"]
    out = df.copy()

    out["timestamp"] = pd.to_datetime(out["timestamp"], utc=True, errors="coerce")
    out["sensor_contact"] = _to_bool_series(out["sensor_contact"])
    out["gps_valid"] = _to_bool_series(out["gps_valid"])

    numeric_cols = [
        "age",
        "heart_rate",
        "spo2",
        "skin_temp",
        "acc_mean",
        "acc_std",
        "acc_max",
        "jerk_max",
        "gyro_mean",
        "latitude",
        "longitude",
    ]
    for col in numeric_cols:
        if col in out.columns:
            out[col] = pd.to_numeric(out[col], errors="coerce")

    out["activity"] = out["activity"].fillna("unknown").astype(str).str.strip().str.lower()

    band_not_worn = ~out["sensor_contact"]
    missing_ts = out["timestamp"].isna()
    missing_vitals = out[list(VITAL_COLUMNS)].isna().any(axis=1)
    missing_motion = out[list(MOTION_COLUMNS)].isna().any(axis=1)

    impossible_mask = pd.Series(False, index=out.index)
    bounds_checks = [
        ("heart_rate", cfg["heart_rate_min"], cfg["heart_rate_max"]),
        ("spo2", cfg["spo2_min"], cfg["spo2_max"]),
        ("skin_temp", cfg["skin_temp_min"], cfg["skin_temp_max"]),
        ("acc_mean", cfg["acc_min"], cfg["acc_max"]),
        ("acc_std", cfg["acc_min"], cfg["acc_max"]),
        ("acc_max", cfg["acc_min"], cfg["acc_max"]),
        ("jerk_max", cfg["jerk_min"], cfg["jerk_max"]),
        ("gyro_mean", cfg["gyro_min"], cfg["gyro_max"]),
    ]

    impossible_counts: dict[str, int] = {}
    for col, lo, hi in bounds_checks:
        col_bad = out[col].notna() & ((out[col] < lo) | (out[col] > hi))
        cnt = int(col_bad.sum())
        if cnt:
            impossible_counts[col] = cnt
        # Null out impossible vital/motion readings so they never poison aggregates
        if col_bad.any():
            out.loc[col_bad, col] = np.nan
        impossible_mask |= col_bad

    lat_bad = out["latitude"].notna() & ((out["latitude"] < cfg["latitude_min"]) | (out["latitude"] > cfg["latitude_max"]))
    lon_bad = out["longitude"].notna() & ((out["longitude"] < cfg["longitude_min"]) | (out["longitude"] > cfg["longitude_max"]))
    gps_coord_bad = lat_bad | lon_bad
    if gps_coord_bad.any():
        out.loc[gps_coord_bad, "gps_valid"] = False
        impossible_counts["gps_coords"] = int(gps_coord_bad.sum())
        impossible_mask |= gps_coord_bad

    gps_missing = out["latitude"].isna() | out["longitude"].isna()
    out.loc[gps_missing, "gps_valid"] = False

    # Mask vitals whenever band is not worn (per SafeNest policy)
    out.loc[band_not_worn, list(VITAL_COLUMNS)] = np.nan

    out["band_not_worn"] = band_not_worn
    out["has_missing_vitals"] = missing_vitals & ~band_not_worn
    out["has_impossible_value"] = impossible_mask
    out["is_valid"] = (~band_not_worn) & (~missing_ts) & (~missing_vitals) & (~missing_motion) & (~impossible_mask)

    # Compact string flag builder (only allocate lists when needed for summaries/DB)
    flags_col: list[list[str]] = [[] for _ in range(len(out))]
    for idx in np.flatnonzero(band_not_worn.to_numpy()):
        flags_col[idx].append("band_not_worn")
    for idx in np.flatnonzero(missing_ts.to_numpy()):
        flags_col[idx].append("missing_timestamp")
    for idx in np.flatnonzero((missing_vitals & ~band_not_worn).to_numpy()):
        flags_col[idx].append("missing_vitals")
    for idx in np.flatnonzero(missing_motion.to_numpy()):
        flags_col[idx].append("missing_motion")
    for idx in np.flatnonzero(impossible_mask.to_numpy()):
        flags_col[idx].append("impossible_value")
    for idx in np.flatnonzero((~out["gps_valid"]).to_numpy()):
        flags_col[idx].append("gps_invalid")
    out["quality_flags"] = flags_col

    summary: dict[str, Any] = {
        "total_rows": int(len(out)),
        "valid_rows": int(out["is_valid"].sum()),
        "band_not_worn_rows": int(band_not_worn.sum()),
        "missing_timestamp_rows": int(missing_ts.sum()),
        "missing_vital_rows": int((missing_vitals & ~band_not_worn).sum()),
        "missing_motion_rows": int(missing_motion.sum()),
        "impossible_value_rows": int(impossible_mask.sum()),
        "impossible_counts_by_column": impossible_counts,
        "gps_invalid_rows": int((~out["gps_valid"]).sum()),
        "child_ids": sorted(out["child_id"].dropna().astype(str).unique().tolist()),
    }
    return out, summary
