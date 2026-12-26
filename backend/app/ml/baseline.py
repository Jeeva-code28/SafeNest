from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from app.core.config import load_age_defaults, resolve_age_group, resolve_time_bucket

MAD_TO_STD = 1.4826


@dataclass
class BaselineStats:
    hr_median: float
    hr_mad: float
    spo2_median: float
    spo2_mad: float
    temp_median: float
    temp_mad: float
    sample_count: int = 0
    is_default: bool = True
    _hr_history: deque[float] = field(default_factory=lambda: deque(maxlen=120), repr=False)
    _spo2_history: deque[float] = field(default_factory=lambda: deque(maxlen=120), repr=False)
    _temp_history: deque[float] = field(default_factory=lambda: deque(maxlen=120), repr=False)

    def hr_usual_range(self, multiplier: float | None = None, floor: float | None = None) -> tuple[float, float]:
        if multiplier is None or floor is None:
            cfg = load_age_defaults()
            k = multiplier if multiplier is not None else float(cfg["usual_range_mad_multiplier"])
            fl = floor if floor is not None else float(cfg["min_mad_floor"]["hr"])
        else:
            k = multiplier
            fl = floor
        spread = k * MAD_TO_STD * max(self.hr_mad, fl)
        return round(max(30.0, self.hr_median - spread), 1), round(min(240.0, self.hr_median + spread), 1)


def default_baseline_for(age: float | int, activity: str, hour: int) -> BaselineStats:
    cfg = load_age_defaults()
    age_group = resolve_age_group(age)
    g = cfg["age_groups"][age_group]
    act_offset = float(cfg["activity_hr_offsets"].get(str(activity).lower(), 0.0))
    return BaselineStats(
        hr_median=float(g["hr_median"]) + act_offset,
        hr_mad=float(g["hr_mad"]),
        spo2_median=float(g["spo2_median"]),
        spo2_mad=float(g["spo2_mad"]),
        temp_median=float(g["temp_median"]),
        temp_mad=float(g["temp_mad"]),
        sample_count=0,
        is_default=True,
    )


def _compute_median_mad(values: list[float] | deque[float], floor: float) -> tuple[float, float]:
    arr = np.asarray(values, dtype=np.float64)
    med = float(np.median(arr))
    mad = float(np.median(np.abs(arr - med)))
    return med, max(mad, floor)


class CausalBaselineTracker:
    """Per-child, per-activity, per-time-bucket rolling median & MAD tracker.

    Strictly causal and updates ONLY from Safe windows with valid vitals
    and sensor_contact == True.
    """

    def __init__(self) -> None:
        self._store: dict[tuple[str, str, str], BaselineStats] = {}
        self._cfg = load_age_defaults()
        self._hour_to_bucket: tuple[str, ...] = tuple(
            next((b for b, hrs in self._cfg["time_buckets"].items() if h in hrs), "afternoon")
            for h in range(24)
        )
        self.hr_multiplier: float = float(self._cfg["usual_range_mad_multiplier"])
        self.hr_mad_floor: float = float(self._cfg["min_mad_floor"]["hr"])

    def get(self, child_id: str, age: float | int, activity: str, hour: int) -> BaselineStats:
        act = str(activity).lower()
        bucket = self._hour_to_bucket[int(hour) % 24]
        key = (child_id, act, bucket)
        if key not in self._store:
            self._store[key] = default_baseline_for(age, act, hour)
        return self._store[key]

    def update_if_safe(
        self,
        child_id: str,
        age: float | int,
        activity: str,
        hour: int,
        status: str,
        hr_mean: float | None,
        spo2_median: float | None,
        temp_mean: float | None,
        sensor_contact: bool,
    ) -> BaselineStats:
        stats = self.get(child_id, age, activity, hour)
        if status != "Safe" or not sensor_contact:
            return stats
        if hr_mean is None or spo2_median is None or temp_mean is None:
            return stats
        if not (np.isfinite(hr_mean) and np.isfinite(spo2_median) and np.isfinite(temp_mean)):
            return stats

        min_samples = int(self._cfg["min_samples_for_personal_override"])
        floors = self._cfg["min_mad_floor"]

        stats._hr_history.append(float(hr_mean))
        stats._spo2_history.append(float(spo2_median))
        stats._temp_history.append(float(temp_mean))
        stats.sample_count += 1

        if stats.sample_count >= min_samples:
            hr_med, hr_mad = _compute_median_mad(stats._hr_history, float(floors["hr"]))
            sp_med, sp_mad = _compute_median_mad(stats._spo2_history, float(floors["spo2"]))
            tm_med, tm_mad = _compute_median_mad(stats._temp_history, float(floors["temp"]))
            stats.hr_median = hr_med
            stats.hr_mad = hr_mad
            stats.spo2_median = sp_med
            stats.spo2_mad = sp_mad
            stats.temp_median = tm_med
            stats.temp_mad = tm_mad
            stats.is_default = False
        return stats

    def snapshot(self, child_id: str | None = None) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for (cid, act, bucket), stats in self._store.items():
            if child_id is not None and cid != child_id:
                continue
            lo, hi = stats.hr_usual_range()
            rows.append(
                {
                    "child_id": cid,
                    "activity": act,
                    "time_bucket": bucket,
                    "hr_median": round(stats.hr_median, 2),
                    "hr_mad": round(stats.hr_mad, 2),
                    "hr_usual_min": lo,
                    "hr_usual_max": hi,
                    "spo2_median": round(stats.spo2_median, 2),
                    "spo2_mad": round(stats.spo2_mad, 2),
                    "temp_median": round(stats.temp_median, 2),
                    "temp_mad": round(stats.temp_mad, 2),
                    "sample_count": stats.sample_count,
                    "is_default": stats.is_default,
                }
            )
        return rows
