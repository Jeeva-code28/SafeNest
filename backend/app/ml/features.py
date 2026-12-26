from __future__ import annotations

import math
from typing import Any

import numpy as np
import pandas as pd

from app.core.config import load_safety_rules
from app.ml.baseline import CausalBaselineTracker
from app.ml.validator import validate_dataframe

FORBIDDEN_FEATURE_COLUMNS = frozenset({"label", "label_source"})

ACTIVITY_TO_CODE: dict[str, int] = {
    "sleeping": 0,
    "resting": 1,
    "studying": 2,
    "walking": 3,
    "playing": 4,
    "running": 5,
    "unknown": 6,
}

# Exact 13 base window features (anomaly_score is appended by the ML pipeline as #14)
BASE_FEATURE_COLUMNS: tuple[str, ...] = (
    "hr_mean",
    "hr_slope",
    "hr_diff_from_baseline",
    "spo2_min",
    "temp_diff",
    "acc_max",
    "jerk_max",
    "stillness_after_impact",
    "geofence_distance",
    "time_outside",
    "speed",
    "activity_code",
    "hour",
)

MODEL_FEATURE_COLUMNS: tuple[str, ...] = BASE_FEATURE_COLUMNS + ("anomaly_score",)


def assert_no_forbidden_features(feature_names: list[str] | tuple[str, ...]) -> None:
    leaked = set(feature_names).intersection(FORBIDDEN_FEATURE_COLUMNS)
    if leaked:
        raise ValueError(f"Forbidden target columns found in feature set: {sorted(leaked)}")


def haversine_meters(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2.0) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2.0) ** 2
    return 2.0 * r * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))


def geofence_distance_meters(
    lat: float | None,
    lon: float | None,
    zones: list[dict[str, Any]] | None,
) -> float:
    """Return distance (meters) outside the nearest active safe zone boundary (0 if inside)."""
    if lat is None or lon is None or not zones:
        return 0.0
    if not (math.isfinite(lat) and math.isfinite(lon)):
        return 0.0
    safe_zones = [
        z for z in zones
        if z.get("active", True) and z.get("zone_type", "safe") != "restricted"
    ]
    if not safe_zones:
        return 0.0
    distances = [
        max(0.0, haversine_meters(lat, lon, float(z["latitude"]), float(z["longitude"])) - float(z["radius_meters"]))
        for z in safe_zones
    ]
    return float(min(distances))


def compute_linear_slope(values: np.ndarray) -> float:
    mask = np.isfinite(values)
    if int(mask.sum()) < 2:
        return 0.0
    x = np.arange(len(values), dtype=np.float64)[mask]
    y = values[mask]
    x_mean = float(x.mean())
    denom = float(np.sum((x - x_mean) ** 2))
    if denom <= 1e-9:
        return 0.0
    return float(np.sum((x - x_mean) * (y - float(y.mean()))) / denom)


def compute_stillness_after_impact(acc_max_arr: np.ndarray, acc_std_arr: np.ndarray, impact_threshold: float = 12.0) -> float:
    """Fraction of samples after the peak impact that are still (low acc_std < 0.15)."""
    valid_acc = np.where(np.isfinite(acc_max_arr), acc_max_arr, -1.0)
    peak_idx = int(np.argmax(valid_acc))
    if valid_acc[peak_idx] < impact_threshold:
        return 0.0
    after_std = acc_std_arr[peak_idx + 1 :]
    after_std = after_std[np.isfinite(after_std)]
    if len(after_std) == 0:
        return 0.0
    return float(np.mean(after_std < 0.15))


def compute_gps_speed_mps(lat_arr: np.ndarray, lon_arr: np.ndarray, gps_valid_arr: np.ndarray) -> float:
    idx = np.flatnonzero(gps_valid_arr & np.isfinite(lat_arr) & np.isfinite(lon_arr))
    if len(idx) < 2:
        return 0.0
    i0, i1 = int(idx[0]), int(idx[-1])
    dt = max(1, i1 - i0)
    dist = haversine_meters(float(lat_arr[i0]), float(lon_arr[i0]), float(lat_arr[i1]), float(lon_arr[i1]))
    return float(min(dist / dt, 60.0))


def _majority_activity(activities: np.ndarray) -> str:
    if len(activities) == 0:
        return "unknown"
    first = activities[0]
    if (activities == first).all():
        return str(first)
    vals, counts = np.unique(activities, return_counts=True)
    return str(vals[int(np.argmax(counts))])


def _majority_label(labels: np.ndarray) -> str | None:
    """Target aggregation for offline training/evaluation ONLY."""
    if len(labels) == 0:
        return None
    first = labels[0]
    if (labels == first).all():
        return str(first)
    em_frac = float(np.mean(labels == "Emergency"))
    if em_frac >= 0.10:
        return "Emergency"
    warn_frac = float(np.mean(labels == "Warning"))
    if warn_frac >= 0.25:
        return "Warning"
    return "Safe"


def extract_window_feature_dict(
    window_df: pd.DataFrame,
    child_id: str,
    age: float,
    baseline_tracker: CausalBaselineTracker,
    zones: list[dict[str, Any]] | None,
    prev_time_outside: float,
    step_seconds: float,
    impact_threshold: float = 12.0,
) -> tuple[dict[str, Any], float]:
    """Extract features for a single 30 s window.

    Never reads `label` or `label_source`. Returns `(feature_dict, new_time_outside)`.
    """
    ts_end = window_df["timestamp"].iloc[-1]
    ts_start = window_df["timestamp"].iloc[0]
    hour = int(ts_end.hour) if pd.notna(ts_end) else 12
    activity = _majority_activity(window_df["activity"].to_numpy())
    activity_code = ACTIVITY_TO_CODE.get(activity, ACTIVITY_TO_CODE["unknown"])

    sensor_contact_ratio = float(window_df["sensor_contact"].mean()) if len(window_df) else 0.0
    sensor_contact = sensor_contact_ratio >= 0.5

    b_stats = baseline_tracker.get(child_id, age, activity, hour)
    hr_usual_min, hr_usual_max = b_stats.hr_usual_range()

    # Motion features
    acc_max_arr = window_df["acc_max"].to_numpy(dtype=np.float64)
    acc_std_arr = window_df["acc_std"].to_numpy(dtype=np.float64)
    jerk_arr = window_df["jerk_max"].to_numpy(dtype=np.float64)
    acc_max_val = float(np.nanmax(acc_max_arr)) if np.isfinite(acc_max_arr).any() else np.nan
    jerk_max_val = float(np.nanmax(jerk_arr)) if np.isfinite(jerk_arr).any() else np.nan
    stillness = compute_stillness_after_impact(acc_max_arr, acc_std_arr, impact_threshold=impact_threshold)

    # Location & geofence features (ALWAYS computed, even when sensor_contact is False!)
    lat_arr = window_df["latitude"].to_numpy(dtype=np.float64)
    lon_arr = window_df["longitude"].to_numpy(dtype=np.float64)
    gps_valid_arr = window_df["gps_valid"].to_numpy(dtype=bool)
    valid_gps_idx = np.flatnonzero(gps_valid_arr & np.isfinite(lat_arr) & np.isfinite(lon_arr))
    if len(valid_gps_idx) > 0:
        last_i = int(valid_gps_idx[-1])
        lat = float(lat_arr[last_i])
        lon = float(lon_arr[last_i])
        gps_valid = True
        geo_dist = geofence_distance_meters(lat, lon, zones)
        speed = compute_gps_speed_mps(lat_arr, lon_arr, gps_valid_arr)
    else:
        lat = None
        lon = None
        gps_valid = False
        geo_dist = 0.0
        speed = 0.0

    new_time_outside = (prev_time_outside + step_seconds) if (gps_valid and geo_dist > 0.0) else (0.0 if gps_valid else prev_time_outside)

    # Vital features (STRICTLY suppressed when band is not worn)
    if sensor_contact:
        hr_arr = window_df["heart_rate"].to_numpy(dtype=np.float64)
        spo2_arr = window_df["spo2"].to_numpy(dtype=np.float64)
        temp_arr = window_df["skin_temp"].to_numpy(dtype=np.float64)
        hr_mean = float(np.nanmean(hr_arr)) if np.isfinite(hr_arr).any() else np.nan
        hr_slope = compute_linear_slope(hr_arr)
        hr_diff = (hr_mean - b_stats.hr_median) if math.isfinite(hr_mean) else np.nan
        spo2_min = float(np.nanmin(spo2_arr)) if np.isfinite(spo2_arr).any() else np.nan
        spo2_med = float(np.nanmedian(spo2_arr)) if np.isfinite(spo2_arr).any() else np.nan
        temp_mean = float(np.nanmean(temp_arr)) if np.isfinite(temp_arr).any() else np.nan
        temp_diff = (temp_mean - b_stats.temp_median) if math.isfinite(temp_mean) else np.nan
    else:
        hr_mean = np.nan
        hr_slope = np.nan
        hr_diff = np.nan
        spo2_min = np.nan
        spo2_med = np.nan
        temp_mean = np.nan
        temp_diff = np.nan

    feat: dict[str, Any] = {
        "child_id": child_id,
        "age": float(age),
        "window_start": ts_start,
        "window_end": ts_end,
        "activity": activity,
        "activity_code": float(activity_code),
        "hour": float(hour),
        "hr_mean": hr_mean,
        "hr_slope": hr_slope,
        "hr_diff_from_baseline": hr_diff,
        "hr_usual_min": hr_usual_min,
        "hr_usual_max": hr_usual_max,
        "spo2_min": spo2_min,
        "spo2_median": spo2_med,
        "skin_temp_mean": temp_mean,
        "temp_diff": temp_diff,
        "acc_max": acc_max_val,
        "jerk_max": jerk_max_val,
        "stillness_after_impact": stillness,
        "geofence_distance": geo_dist,
        "time_outside": new_time_outside,
        "speed": speed,
        "latitude": lat,
        "longitude": lon,
        "gps_valid": gps_valid,
        "sensor_contact": sensor_contact,
    }
    return feat, new_time_outside


def stream_windows_from_csv(
    csv_path: str,
    zones: list[dict[str, Any]] | None = None,
    window_seconds: int = 30,
    step_seconds: int = 5,
    chunk_size: int = 86_400,
    update_baseline_from_labels: bool = False,
) -> pd.DataFrame:
    """Stream a 1 Hz CSV in chunks and emit 30 s / 5 s stepped feature rows.

    Keeping `chunk_size` at 1 day keeps peak RAM low even on 7-day / 12-child datasets.
    `update_baseline_from_labels` is intended ONLY for offline training folds where
    labels are known; during LOCO test evaluation and live inference, keep it False
    so baselines only update from predicted Safe windows.
    """
    rules = load_safety_rules()
    impact_thr = float(rules["global_rules"]["impact_acc_warning_min"]) - 2.0
    tracker = CausalBaselineTracker()

    rows_out: list[dict[str, Any]] = []
    carry_df: pd.DataFrame | None = None
    prev_time_outside: dict[str, float] = {}

    for chunk in pd.read_csv(csv_path, chunksize=chunk_size):
        clean, _summary = validate_dataframe(chunk, rules=rules)
        clean = clean.dropna(subset=["timestamp"]).sort_values("timestamp").reset_index(drop=True)
        if carry_df is not None and not carry_df.empty:
            clean = pd.concat([carry_df, clean], ignore_index=True)

        n = len(clean)
        if n < window_seconds:
            carry_df = clean
            continue

        # Pre-extract contiguous NumPy arrays for fast chunked windowing
        child_arr = clean["child_id"].astype(str).to_numpy()
        age_arr = clean["age"].to_numpy(dtype=np.float64)
        ts_arr = clean["timestamp"].to_numpy()
        hour_arr = clean["timestamp"].dt.hour.to_numpy(dtype=np.int16)
        act_arr = clean["activity"].astype(str).to_numpy()
        sc_arr = clean["sensor_contact"].to_numpy(dtype=bool)
        hr_arr = clean["heart_rate"].to_numpy(dtype=np.float64)
        spo2_arr = clean["spo2"].to_numpy(dtype=np.float64)
        temp_arr = clean["skin_temp"].to_numpy(dtype=np.float64)
        acc_max_col = clean["acc_max"].to_numpy(dtype=np.float64)
        acc_std_col = clean["acc_std"].to_numpy(dtype=np.float64)
        jerk_col = clean["jerk_max"].to_numpy(dtype=np.float64)
        lat_col = clean["latitude"].to_numpy(dtype=np.float64)
        lon_col = clean["longitude"].to_numpy(dtype=np.float64)
        gps_col = clean["gps_valid"].to_numpy(dtype=bool)
        has_label = "label" in clean.columns
        lbl_col = clean["label"].astype(str).to_numpy() if has_label else None

        # Precompute safe-zone geometry for fast vectorized distance
        safe_zones = [
            (float(z["latitude"]), float(z["longitude"]), float(z["radius_meters"]))
            for z in (zones or [])
            if z.get("active", True) and z.get("zone_type", "safe") != "restricted"
        ]

        last_start = n - window_seconds
        x_idx = np.arange(window_seconds, dtype=np.float64)

        for start_i in range(0, last_start + 1, step_seconds):
            end_i = start_i + window_seconds
            cid = child_arr[end_i - 1]
            age_slice = age_arr[start_i:end_i]
            age = float(age_slice[np.isfinite(age_slice)][-1]) if np.isfinite(age_slice).any() else 7.0
            hour = int(hour_arr[end_i - 1])
            activity = _majority_activity(act_arr[start_i:end_i])
            activity_code = ACTIVITY_TO_CODE.get(activity, ACTIVITY_TO_CODE["unknown"])
            sensor_contact = bool(sc_arr[start_i:end_i].mean() >= 0.5)

            b_stats = tracker.get(cid, age, activity, hour)
            hr_usual_min, hr_usual_max = b_stats.hr_usual_range(tracker.hr_multiplier, tracker.hr_mad_floor)

            am_s = acc_max_col[start_i:end_i]
            as_s = acc_std_col[start_i:end_i]
            jm_s = jerk_col[start_i:end_i]
            acc_max_val = float(np.nanmax(am_s)) if np.isfinite(am_s).any() else np.nan
            jerk_max_val = float(np.nanmax(jm_s)) if np.isfinite(jm_s).any() else np.nan
            stillness = compute_stillness_after_impact(am_s, as_s, impact_threshold=impact_thr)

            lat_s = lat_col[start_i:end_i]
            lon_s = lon_col[start_i:end_i]
            gps_s = gps_col[start_i:end_i]
            valid_gps = np.flatnonzero(gps_s & np.isfinite(lat_s) & np.isfinite(lon_s))
            if len(valid_gps) > 0:
                last_g = int(valid_gps[-1])
                lat = float(lat_s[last_g])
                lon = float(lon_s[last_g])
                gps_valid = True
                if safe_zones:
                    geo_dist = min(
                        max(0.0, haversine_meters(lat, lon, zlat, zlon) - zrad)
                        for zlat, zlon, zrad in safe_zones
                    )
                else:
                    geo_dist = 0.0
                if len(valid_gps) >= 2:
                    i0, i1 = int(valid_gps[0]), int(valid_gps[-1])
                    dt = max(1, i1 - i0)
                    speed = min(haversine_meters(float(lat_s[i0]), float(lon_s[i0]), float(lat_s[i1]), float(lon_s[i1])) / dt, 60.0)
                else:
                    speed = 0.0
            else:
                lat = None
                lon = None
                gps_valid = False
                geo_dist = 0.0
                speed = 0.0

            t_out = prev_time_outside.get(cid, 0.0)
            new_t_out = (t_out + float(step_seconds)) if (gps_valid and geo_dist > 0.0) else (0.0 if gps_valid else t_out)
            prev_time_outside[cid] = new_t_out

            if sensor_contact:
                hr_s = hr_arr[start_i:end_i]
                sp_s = spo2_arr[start_i:end_i]
                tm_s = temp_arr[start_i:end_i]
                hr_fin = np.isfinite(hr_s)
                if hr_fin.any():
                    hr_mean = float(hr_s[hr_fin].mean())
                    hr_diff = hr_mean - b_stats.hr_median
                    if int(hr_fin.sum()) >= 2:
                        xv = x_idx[hr_fin]
                        yv = hr_s[hr_fin]
                        xm = xv.mean()
                        denom = float(np.sum((xv - xm) ** 2))
                        hr_slope = float(np.sum((xv - xm) * (yv - yv.mean())) / denom) if denom > 1e-9 else 0.0
                    else:
                        hr_slope = 0.0
                else:
                    hr_mean = np.nan
                    hr_slope = 0.0
                    hr_diff = np.nan

                sp_fin = np.isfinite(sp_s)
                spo2_min = float(sp_s[sp_fin].min()) if sp_fin.any() else np.nan
                spo2_med = float(np.median(sp_s[sp_fin])) if sp_fin.any() else np.nan

                tm_fin = np.isfinite(tm_s)
                temp_mean = float(tm_s[tm_fin].mean()) if tm_fin.any() else np.nan
                temp_diff = (temp_mean - b_stats.temp_median) if math.isfinite(temp_mean) else np.nan
            else:
                hr_mean = np.nan
                hr_slope = 0.0
                hr_diff = np.nan
                spo2_min = np.nan
                spo2_med = np.nan
                temp_mean = np.nan
                temp_diff = np.nan

            feat: dict[str, Any] = {
                "child_id": cid,
                "age": age,
                "window_start": ts_arr[start_i],
                "window_end": ts_arr[end_i - 1],
                "activity": activity,
                "activity_code": float(activity_code),
                "hour": float(hour),
                "hr_mean": hr_mean,
                "hr_slope": hr_slope,
                "hr_diff_from_baseline": hr_diff,
                "hr_usual_min": hr_usual_min,
                "hr_usual_max": hr_usual_max,
                "spo2_min": spo2_min,
                "spo2_median": spo2_med,
                "skin_temp_mean": temp_mean,
                "temp_diff": temp_diff,
                "acc_max": acc_max_val,
                "jerk_max": jerk_max_val,
                "stillness_after_impact": stillness,
                "geofence_distance": geo_dist,
                "time_outside": new_t_out,
                "speed": speed,
                "latitude": lat,
                "longitude": lon,
                "gps_valid": gps_valid,
                "sensor_contact": sensor_contact,
            }

            if lbl_col is not None:
                lbl = _majority_label(lbl_col[start_i:end_i])
                feat["target_label"] = lbl
                if update_baseline_from_labels and lbl == "Safe" and sensor_contact:
                    tracker.update_if_safe(
                        child_id=cid,
                        age=age,
                        activity=activity,
                        hour=hour,
                        status="Safe",
                        hr_mean=None if not math.isfinite(hr_mean) else hr_mean,
                        spo2_median=None if not math.isfinite(spo2_med) else spo2_med,
                        temp_mean=None if not math.isfinite(temp_mean) else temp_mean,
                        sensor_contact=True,
                    )
            rows_out.append(feat)

        # Keep tail rows needed so next chunk's windows remain contiguous
        next_start = ((last_start // step_seconds) + 1) * step_seconds
        carry_df = clean.iloc[next_start:].reset_index(drop=True)

    assert_no_forbidden_features(BASE_FEATURE_COLUMNS)
    return pd.DataFrame(rows_out)
