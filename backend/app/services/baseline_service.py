from __future__ import annotations

from sqlalchemy.orm import Session

from app.core.config import resolve_time_bucket
from app.ml.baseline import BaselineStats
from app.models import Baseline


def sync_baseline_to_db(
    db: Session,
    child_id: str,
    activity: str,
    hour: int,
    stats: BaselineStats,
) -> Baseline:
    act = str(activity).lower()
    bucket = resolve_time_bucket(hour)
    row = (
        db.query(Baseline)
        .filter(
            Baseline.child_id == child_id,
            Baseline.activity == act,
            Baseline.time_bucket == bucket,
        )
        .first()
    )
    if row is None:
        row = Baseline(
            child_id=child_id,
            activity=act,
            time_bucket=bucket,
            hr_median=round(stats.hr_median, 2),
            hr_mad=round(stats.hr_mad, 2),
            spo2_median=round(stats.spo2_median, 2),
            spo2_mad=round(stats.spo2_mad, 2),
            temp_median=round(stats.temp_median, 2),
            temp_mad=round(stats.temp_mad, 2),
            sample_count=stats.sample_count,
            is_default=stats.is_default,
        )
        db.add(row)
    else:
        row.hr_median = round(stats.hr_median, 2)
        row.hr_mad = round(stats.hr_mad, 2)
        row.spo2_median = round(stats.spo2_median, 2)
        row.spo2_mad = round(stats.spo2_mad, 2)
        row.temp_median = round(stats.temp_median, 2)
        row.temp_mad = round(stats.temp_mad, 2)
        row.sample_count = stats.sample_count
        row.is_default = stats.is_default
        db.add(row)
    db.flush()
    return row
