"""Synthetic 1 Hz wearable CSV generator for SafeNest.

Generates:
  - 12 fictional children over 7 days (1 row/second per child -> per-child CSVs)
  - 1 compact demo upload CSV covering all test scenarios (Safe, Warning,
    band-not-worn, band-not-worn + geofence Emergency, fall Emergency, recovery)
  - metadata.json with child profiles and safe zone definitions
"""
from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from app.core.config import get_settings, load_age_defaults, resolve_age_group

CSV_COLUMNS = [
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
]

ACTIVITY_LIST = ("sleeping", "resting", "studying", "walking", "playing", "running")


@dataclass(frozen=True)
class ChildProfile:
    child_id: str
    name: str
    age: int
    age_group: str
    hr_offset: float
    temp_offset: float
    spo2_offset: float
    home_lat: float
    home_lon: float
    school_lat: float
    school_lon: float
    park_lat: float
    park_lon: float

    def to_metadata(self) -> dict[str, Any]:
        return {
            "child_id": self.child_id,
            "name": self.name,
            "age": self.age,
            "age_group": self.age_group,
            "zones": [
                {
                    "name": "Home",
                    "zone_type": "home",
                    "latitude": round(self.home_lat, 6),
                    "longitude": round(self.home_lon, 6),
                    "radius_meters": 120.0,
                },
                {
                    "name": "School",
                    "zone_type": "school",
                    "latitude": round(self.school_lat, 6),
                    "longitude": round(self.school_lon, 6),
                    "radius_meters": 150.0,
                },
                {
                    "name": "Park",
                    "zone_type": "park",
                    "latitude": round(self.park_lat, 6),
                    "longitude": round(self.park_lon, 6),
                    "radius_meters": 130.0,
                },
            ],
        }


CHILD_SPECS: list[tuple[str, str, int]] = [
    ("child_01", "Aarav", 7),
    ("child_02", "Maya", 3),
    ("child_03", "Rohan", 10),
    ("child_04", "Diya", 5),
    ("child_05", "Kabir", 8),
    ("child_06", "Ananya", 2),
    ("child_07", "Vihaan", 11),
    ("child_08", "Sara", 6),
    ("child_09", "Ishaan", 4),
    ("child_10", "Neha", 9),
    ("child_11", "Arjun", 12),
    ("child_12", "Tara", 3),
]


def build_child_profiles(num_children: int = 12, seed: int = 42) -> list[ChildProfile]:
    rng = np.random.default_rng(seed)
    base_lat, base_lon = 12.9716, 77.5946
    profiles: list[ChildProfile] = []
    for idx, (cid, name, age) in enumerate(CHILD_SPECS[:num_children]):
        lat_shift = (idx % 4) * 0.008 + float(rng.uniform(-0.001, 0.001))
        lon_shift = (idx // 4) * 0.009 + float(rng.uniform(-0.001, 0.001))
        home_lat = base_lat + lat_shift
        home_lon = base_lon + lon_shift
        school_lat = home_lat + 0.0042  # ~460 m north
        school_lon = home_lon + 0.0031  # ~335 m east
        park_lat = home_lat - 0.0028    # ~310 m south
        park_lon = home_lon + 0.0026    # ~280 m east
        profiles.append(
            ChildProfile(
                child_id=cid,
                name=name,
                age=age,
                age_group=resolve_age_group(age),
                hr_offset=float(rng.normal(0.0, 4.5)),
                temp_offset=float(rng.normal(0.0, 0.12)),
                spo2_offset=float(rng.normal(0.0, 0.25)),
                home_lat=home_lat,
                home_lon=home_lon,
                school_lat=school_lat,
                school_lon=school_lon,
                park_lat=park_lat,
                park_lon=park_lon,
            )
        )
    return profiles


def _meters_to_lat_lon(dx_m: float | np.ndarray, dy_m: float | np.ndarray, ref_lat: float) -> tuple[Any, Any]:
    dlat = dy_m / 111_320.0
    dlon = dx_m / (111_320.0 * np.cos(np.radians(ref_lat)))
    return dlat, dlon


def _build_schedule_arrays(
    n_seconds: int,
    day_index: int,
    start_dt: datetime,
    rng: np.random.Generator,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return activity codes (int), target zone code (0=home, 1=school, 2=park)."""
    hours = ((np.arange(n_seconds) + start_dt.hour * 3600 + start_dt.minute * 60 + start_dt.second) / 3600.0) % 24.0
    is_weekend = (start_dt + timedelta(days=day_index)).weekday() >= 5

    act = np.zeros(n_seconds, dtype=np.int8)  # 0=sleeping
    zone = np.zeros(n_seconds, dtype=np.int8)  # 0=home

    # Slight day-to-day schedule jitter (+/- 20 min)
    wake_shift = float(rng.uniform(-0.25, 0.25))
    sleep_shift = float(rng.uniform(-0.30, 0.30))

    if is_weekend:
        act[(hours >= 7.0 + wake_shift) & (hours < 8.5)] = 1    # resting
        act[(hours >= 8.5) & (hours < 10.0)] = 3                # walking
        act[(hours >= 10.0) & (hours < 12.0)] = 4               # playing
        zone[(hours >= 10.0) & (hours < 12.0)] = 2              # park
        act[(hours >= 12.0) & (hours < 14.5)] = 1               # resting
        act[(hours >= 14.5) & (hours < 16.0)] = 2               # studying
        act[(hours >= 16.0) & (hours < 17.5)] = 4               # playing
        zone[(hours >= 16.0) & (hours < 18.0)] = 2              # park
        act[(hours >= 17.5) & (hours < 18.1)] = 5               # running
        act[(hours >= 18.1) & (hours < 20.0)] = 3               # walking
        act[(hours >= 20.0) & (hours < 21.8 + sleep_shift)] = 1 # resting
    else:
        act[(hours >= 6.5 + wake_shift) & (hours < 7.8)] = 1    # resting
        act[(hours >= 7.8) & (hours < 8.3)] = 3                 # walking to school
        act[(hours >= 8.3) & (hours < 10.8)] = 2                # studying
        zone[(hours >= 8.3) & (hours < 14.3)] = 1               # school
        act[(hours >= 10.8) & (hours < 11.4)] = 4               # recess playing
        act[(hours >= 11.4) & (hours < 14.3)] = 2               # studying
        act[(hours >= 14.3) & (hours < 14.8)] = 3               # walking home
        act[(hours >= 14.8) & (hours < 16.0)] = 1               # resting
        act[(hours >= 16.0) & (hours < 17.2)] = 4               # playing at park
        zone[(hours >= 16.0) & (hours < 17.7)] = 2              # park
        act[(hours >= 17.2) & (hours < 17.7)] = 5               # running
        act[(hours >= 17.7) & (hours < 18.3)] = 3               # walking home
        act[(hours >= 18.3) & (hours < 19.7)] = 2               # studying
        act[(hours >= 19.7) & (hours < 21.5 + sleep_shift)] = 1 # resting

    return act, zone, hours


def _smooth_series(arr: np.ndarray, alpha: float = 0.05) -> np.ndarray:
    """Fast vectorized exponential smoothing using chunked cumulative blocks."""
    out = arr.copy()
    # Simple moving-average smoothing in O(n) via cumsum for speed on 86,400 samples
    win = max(1, int(round(1.0 / max(alpha, 0.01))))
    if win <= 1 or len(arr) < win:
        return out
    csum = np.cumsum(np.insert(arr, 0, 0.0))
    smoothed = (csum[win:] - csum[:-win]) / win
    out[win - 1 :] = smoothed
    out[: win - 1] = arr[: win - 1]
    return out


def generate_day_dataframe(
    profile: ChildProfile,
    day_index: int,
    day_start: datetime,
    rng: np.random.Generator,
    duration_seconds: int = 86_400,
    inject_events: bool = True,
) -> pd.DataFrame:
    age_cfg = load_age_defaults()
    group_cfg = age_cfg["age_groups"][profile.age_group]
    act_offsets = age_cfg["activity_hr_offsets"]

    n = duration_seconds
    act_code, zone_code, hours = _build_schedule_arrays(n, day_index, day_start, rng)
    activity_names = np.array(ACTIVITY_LIST, dtype=object)[act_code]

    # Day-to-day physiological variation
    day_hr_drift = float(rng.normal(0.0, 2.2))
    day_temp_drift = float(rng.normal(0.0, 0.08))

    # Circadian rhythm (lower HR & temp at night, peak mid-afternoon)
    circadian_hr = 3.5 * np.sin((hours - 8.0) * 2.0 * np.pi / 24.0)
    circadian_temp = 0.22 * np.sin((hours - 9.0) * 2.0 * np.pi / 24.0)

    offset_lookup = np.array([act_offsets[a] for a in ACTIVITY_LIST], dtype=np.float64)
    hr_target = group_cfg["hr_median"] + profile.hr_offset + day_hr_drift + circadian_hr + offset_lookup[act_code]
    hr = _smooth_series(hr_target, alpha=0.04) + rng.normal(0.0, 2.6, size=n)

    spo2_target = group_cfg["spo2_median"] + profile.spo2_offset - 0.15 * (act_code == 5)
    spo2 = spo2_target + rng.normal(0.0, 0.35, size=n)

    temp_target = group_cfg["temp_median"] + profile.temp_offset + day_temp_drift + circadian_temp + 0.12 * (act_code >= 4)
    skin_temp = _smooth_series(temp_target, alpha=0.02) + rng.normal(0.0, 0.07, size=n)

    # Motion features by activity
    acc_mean_tbl = np.array([0.08, 0.18, 0.22, 1.15, 2.20, 3.60])
    acc_std_tbl = np.array([0.03, 0.08, 0.10, 0.45, 0.95, 1.45])
    acc_max_tbl = np.array([0.25, 0.65, 0.75, 2.60, 5.20, 8.60])
    jerk_tbl = np.array([0.20, 0.50, 0.60, 2.10, 5.00, 9.20])
    gyro_tbl = np.array([0.05, 0.15, 0.20, 0.90, 1.90, 3.10])

    acc_mean = np.clip(acc_mean_tbl[act_code] + rng.normal(0.0, 0.06, size=n), 0.01, 30.0)
    acc_std = np.clip(acc_std_tbl[act_code] + rng.normal(0.0, 0.05, size=n), 0.005, 20.0)
    acc_max = np.clip(acc_max_tbl[act_code] + rng.normal(0.0, 0.22, size=n), acc_mean, 40.0)
    jerk_max = np.clip(jerk_tbl[act_code] + rng.normal(0.0, 0.35, size=n), 0.05, 100.0)
    gyro_mean = np.clip(gyro_tbl[act_code] + rng.normal(0.0, 0.08, size=n), 0.01, 25.0)

    # GPS positions within assigned safe zone
    zone_lats = np.array([profile.home_lat, profile.school_lat, profile.park_lat])
    zone_lons = np.array([profile.home_lon, profile.school_lon, profile.park_lon])
    center_lat = zone_lats[zone_code]
    center_lon = zone_lons[zone_code]

    # Small random walk inside zone radius
    drift_x = np.sin(np.arange(n) / 140.0 + day_index) * 25.0 + rng.normal(0.0, 1.8, size=n)
    drift_y = np.cos(np.arange(n) / 165.0 + day_index) * 25.0 + rng.normal(0.0, 1.8, size=n)
    dlat, dlon = _meters_to_lat_lon(drift_x, drift_y, profile.home_lat)
    latitude = center_lat + dlat
    longitude = center_lon + dlon

    gps_valid = np.ones(n, dtype=bool)
    sensor_contact = np.ones(n, dtype=bool)
    label = np.full(n, "Safe", dtype=object)

    if inject_events and n >= 7200:
        # 1) Brief GPS dropouts (indoors / tunnel)
        for _ in range(int(rng.integers(2, 5))):
            s = int(rng.integers(600, n - 400))
            dur = int(rng.integers(30, 120))
            gps_valid[s : s + dur] = False

        # 2) Band-not-worn episode (bath / charging, e.g., 5–10 min)
        bnw_start = int(rng.integers(int(n * 0.78), int(n * 0.88)))
        bnw_dur = int(rng.integers(180, 420))
        bnw_end = min(n, bnw_start + bnw_dur)
        sensor_contact[bnw_start:bnw_end] = False
        label[bnw_start:bnw_end] = "Warning"

        # 3) Warning Scenario A: Elevated HR & mild fever/discomfort (3–5 min)
        w1_start = int(rng.integers(int(n * 0.14), int(n * 0.25)))
        w1_dur = int(rng.integers(150, 300))
        w1_end = min(n, w1_start + w1_dur)
        hr[w1_start:w1_end] += rng.uniform(32.0, 44.0)
        skin_temp[w1_start:w1_end] += rng.uniform(1.5, 2.0)
        spo2[w1_start:w1_end] -= rng.uniform(1.0, 2.2)
        label[w1_start:w1_end] = "Warning"

        # 4) Warning Scenario B: Mild SpO2 dip (2–3 min)
        if day_index % 2 == 0:
            w2_start = int(rng.integers(int(n * 0.35), int(n * 0.45)))
            w2_dur = int(rng.integers(90, 180))
            w2_end = min(n, w2_start + w2_dur)
            spo2[w2_start:w2_end] = rng.uniform(90.8, 92.4) + rng.normal(0.0, 0.25, size=w2_end - w2_start)
            hr[w2_start:w2_end] += rng.uniform(18.0, 28.0)
            label[w2_start:w2_end] = "Warning"

        # 5) Warning Scenario C: Outside safe zone (~240 m) for ~4 min
        if day_index % 2 == 1:
            w3_start = int(rng.integers(int(n * 0.56), int(n * 0.66)))
            w3_dur = int(rng.integers(200, 280))
            w3_end = min(n, w3_start + w3_dur)
            dlat_out, dlon_out = _meters_to_lat_lon(300.0, 260.0, profile.home_lat)
            latitude[w3_start:w3_end] = profile.home_lat + dlat_out + rng.normal(0.0, 1e-5, size=w3_end - w3_start)
            longitude[w3_start:w3_end] = profile.home_lon + dlon_out + rng.normal(0.0, 1e-5, size=w3_end - w3_start)
            gps_valid[w3_start:w3_end] = True
            label[w3_start:w3_end] = "Warning"

        # 6) Emergency Scenario (varied by day_index)
        em_kind = day_index % 4
        if em_kind == 0:
            # Fall / hard impact followed by prolonged stillness
            e_start = int(rng.integers(int(n * 0.67), int(n * 0.74)))
            e_end = min(n, e_start + 120)
            # Impact spike in first 3 seconds
            acc_max[e_start : e_start + 3] = rng.uniform(21.0, 29.0, size=3)
            jerk_max[e_start : e_start + 3] = rng.uniform(42.0, 68.0, size=3)
            gyro_mean[e_start : e_start + 3] = rng.uniform(8.0, 14.0, size=3)
            # Prolonged stillness afterwards
            acc_mean[e_start + 3 : e_end] = rng.uniform(0.02, 0.06, size=e_end - (e_start + 3))
            acc_std[e_start + 3 : e_end] = rng.uniform(0.005, 0.02, size=e_end - (e_start + 3))
            acc_max[e_start + 3 : e_end] = rng.uniform(0.08, 0.22, size=e_end - (e_start + 3))
            jerk_max[e_start + 3 : e_end] = rng.uniform(0.05, 0.20, size=e_end - (e_start + 3))
            hr[e_start:e_end] += rng.uniform(35.0, 50.0)
            label[e_start:e_end] = "Emergency"
        elif em_kind == 1:
            # Critical hypoxemia (SpO2 < 90)
            e_start = int(rng.integers(int(n * 0.46), int(n * 0.54)))
            e_end = min(n, e_start + 120)
            spo2[e_start:e_end] = rng.uniform(83.0, 88.2) + rng.normal(0.0, 0.4, size=e_end - e_start)
            hr[e_start:e_end] += rng.uniform(38.0, 55.0)
            label[e_start:e_end] = "Emergency"
        elif em_kind == 2:
            # Far geofence breach (> 650 m away from all zones)
            e_start = int(rng.integers(int(n * 0.67), int(n * 0.74)))
            e_end = min(n, e_start + 180)
            dlat_far, dlon_far = _meters_to_lat_lon(-850.0, -780.0, profile.home_lat)
            latitude[e_start:e_end] = profile.home_lat + dlat_far + rng.normal(0.0, 1e-5, size=e_end - e_start)
            longitude[e_start:e_end] = profile.home_lon + dlon_far + rng.normal(0.0, 1e-5, size=e_end - e_start)
            gps_valid[e_start:e_end] = True
            label[e_start:e_end] = "Emergency"
        else:
            # High fever + severe tachycardia
            e_start = int(rng.integers(int(n * 0.26), int(n * 0.34)))
            e_end = min(n, e_start + 150)
            skin_temp[e_start:e_end] = rng.uniform(39.0, 39.8) + rng.normal(0.0, 0.1, size=e_end - e_start)
            hr[e_start:e_end] += rng.uniform(55.0, 75.0)
            label[e_start:e_end] = "Emergency"

    # Clamp to physical bounds (keep realistic noise without accidental impossibilities)
    hr = np.clip(hr, 38.0, 215.0)
    spo2 = np.clip(spo2, 72.0, 100.0)
    skin_temp = np.clip(skin_temp, 32.0, 41.0)

    # Occasional minor random missing/noisy sensor artifact (~0.05%) on non-event safe rows
    safe_idx = np.flatnonzero(label == "Safe")
    if len(safe_idx) > 1000:
        n_art = max(1, int(len(safe_idx) * 0.0002))
        art_pos = rng.choice(safe_idx, size=n_art, replace=False)
        hr[art_pos] = np.nan

    # Format timestamps cleanly as ISO-8601 UTC strings
    base_ns = int(day_start.timestamp())
    ts = pd.to_datetime(np.arange(n, dtype=np.int64) + base_ns, unit="s", utc=True)

    return pd.DataFrame(
        {
            "child_id": profile.child_id,
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "age": profile.age,
            "heart_rate": np.round(hr, 1),
            "spo2": np.round(spo2, 1),
            "skin_temp": np.round(skin_temp, 2),
            "acc_mean": np.round(acc_mean, 3),
            "acc_std": np.round(acc_std, 3),
            "acc_max": np.round(acc_max, 3),
            "jerk_max": np.round(jerk_max, 3),
            "gyro_mean": np.round(gyro_mean, 3),
            "latitude": np.round(latitude, 6),
            "longitude": np.round(longitude, 6),
            "gps_valid": gps_valid.astype(int),
            "activity": activity_names,
            "sensor_contact": sensor_contact.astype(int),
            "label": label,
            "label_source": "simulated",
        }
    )


def generate_demo_upload_csv(profile: ChildProfile, output_path: Path, seed: int = 123) -> Path:
    """Create a compact 1-hour (3,600 s) demo CSV covering every SafeNest test scenario.

    Timeline (seconds):
      0 - 1199   : Safe baseline (resting/walking inside Home zone)
      1200 - 1499: Warning (elevated HR & skin temp while resting)
      1500 - 1799: Safe recovery
      1800 - 1979: Band not worn (sensor_contact=0) inside Home -> Warning, alert_id=null
      1980 - 2159: Band not worn + far outside safe zone -> Emergency + immediate alert
      2160 - 2519: Safe back home
      2520 - 2699: Fall / impact + stillness Emergency -> immediate alert
      2700 - 3599: Safe recovery
    """
    rng = np.random.default_rng(seed)
    n = 3600
    start_dt = datetime(2026, 12, 20, 15, 0, 0, tzinfo=timezone.utc)
    age_cfg = load_age_defaults()["age_groups"][profile.age_group]

    activity = np.full(n, "resting", dtype=object)
    activity[300:600] = "walking"
    activity[600:900] = "playing"
    activity[900:1200] = "resting"

    base_hr = np.full(n, age_cfg["hr_median"] - 4.0 + profile.hr_offset)
    base_hr[300:600] += 16.0
    base_hr[600:900] += 28.0
    hr = base_hr + rng.normal(0.0, 2.0, size=n)
    spo2 = age_cfg["spo2_median"] + rng.normal(0.0, 0.3, size=n)
    skin_temp = age_cfg["temp_median"] + rng.normal(0.0, 0.06, size=n)

    acc_mean = np.full(n, 0.18) + rng.normal(0.0, 0.03, size=n)
    acc_std = np.full(n, 0.08) + rng.normal(0.0, 0.02, size=n)
    acc_max = np.full(n, 0.65) + rng.normal(0.0, 0.10, size=n)
    jerk_max = np.full(n, 0.50) + rng.normal(0.0, 0.10, size=n)
    gyro_mean = np.full(n, 0.15) + rng.normal(0.0, 0.03, size=n)

    # Active walking/playing motion
    acc_mean[300:600] = 1.1 + rng.normal(0.0, 0.1, size=300)
    acc_std[300:600] = 0.45 + rng.normal(0.0, 0.05, size=300)
    acc_max[300:600] = 2.6 + rng.normal(0.0, 0.25, size=300)
    jerk_max[300:600] = 2.0 + rng.normal(0.0, 0.3, size=300)
    acc_mean[600:900] = 2.1 + rng.normal(0.0, 0.2, size=300)
    acc_std[600:900] = 0.9 + rng.normal(0.0, 0.1, size=300)
    acc_max[600:900] = 5.0 + rng.normal(0.0, 0.4, size=300)
    jerk_max[600:900] = 4.6 + rng.normal(0.0, 0.5, size=300)

    dlat, dlon = _meters_to_lat_lon(
        rng.normal(0.0, 8.0, size=n),
        rng.normal(0.0, 8.0, size=n),
        profile.home_lat,
    )
    latitude = profile.home_lat + dlat
    longitude = profile.home_lon + dlon
    gps_valid = np.ones(n, dtype=bool)
    sensor_contact = np.ones(n, dtype=bool)
    label = np.full(n, "Safe", dtype=object)

    # Warning: elevated HR + skin temp while resting
    hr[1200:1500] += 42.0
    skin_temp[1200:1500] += 1.8
    spo2[1200:1500] -= 2.2
    label[1200:1500] = "Warning"

    # Band not worn (inside Home) -> Warning, alert_id null
    sensor_contact[1800:1980] = False
    label[1800:1980] = "Warning"

    # Band not worn + far geofence breach -> Emergency + immediate alert
    sensor_contact[1980:2160] = False
    out_dlat, out_dlon = _meters_to_lat_lon(780.0, 720.0, profile.home_lat)
    latitude[1980:2160] = profile.home_lat + out_dlat + rng.normal(0.0, 1e-5, size=180)
    longitude[1980:2160] = profile.home_lon + out_dlon + rng.normal(0.0, 1e-5, size=180)
    label[1980:2160] = "Emergency"

    # Fall / hard impact + stillness -> Emergency
    acc_max[2520:2523] = np.array([24.5, 27.1, 22.8])
    jerk_max[2520:2523] = np.array([52.0, 61.5, 48.0])
    gyro_mean[2520:2523] = np.array([10.5, 12.1, 9.8])
    acc_mean[2523:2700] = 0.03
    acc_std[2523:2700] = 0.01
    acc_max[2523:2700] = 0.12
    jerk_max[2523:2700] = 0.08
    hr[2520:2700] += 40.0
    label[2520:2700] = "Emergency"

    ts = pd.to_datetime(np.arange(n, dtype=np.int64) + int(start_dt.timestamp()), unit="s", utc=True)
    df = pd.DataFrame(
        {
            "child_id": profile.child_id,
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "age": profile.age,
            "heart_rate": np.round(np.clip(hr, 40.0, 210.0), 1),
            "spo2": np.round(np.clip(spo2, 75.0, 100.0), 1),
            "skin_temp": np.round(np.clip(skin_temp, 32.0, 41.0), 2),
            "acc_mean": np.round(np.clip(acc_mean, 0.01, 40.0), 3),
            "acc_std": np.round(np.clip(acc_std, 0.005, 30.0), 3),
            "acc_max": np.round(np.clip(acc_max, 0.05, 45.0), 3),
            "jerk_max": np.round(np.clip(jerk_max, 0.05, 120.0), 3),
            "gyro_mean": np.round(np.clip(gyro_mean, 0.01, 30.0), 3),
            "latitude": np.round(latitude, 6),
            "longitude": np.round(longitude, 6),
            "gps_valid": gps_valid.astype(int),
            "activity": activity,
            "sensor_contact": sensor_contact.astype(int),
            "label": label,
            "label_source": "simulated",
        }
    )
    output_path.parent.mkdir(parents=True, exist_ok=True)
    df.to_csv(output_path, index=False)
    return output_path


def generate_dataset(
    output_dir: Path | None = None,
    num_children: int = 12,
    num_days: int = 7,
    seconds_per_day: int = 86_400,
    seed: int = 42,
    include_demo: bool = True,
) -> dict[str, Any]:
    settings = get_settings()
    out_dir = output_dir or settings.synthetic_path
    out_dir.mkdir(parents=True, exist_ok=True)

    profiles = build_child_profiles(num_children=num_children, seed=seed)
    start_dt = datetime(2026, 12, 14, 0, 0, 0, tzinfo=timezone.utc)
    rng = np.random.default_rng(seed)

    generated_files: list[str] = []
    class_counts = {"Safe": 0, "Warning": 0, "Emergency": 0}
    total_rows = 0

    for profile in profiles:
        child_csv = out_dir / f"{profile.child_id}.csv"
        if child_csv.exists():
            child_csv.unlink()
        for day_idx in range(num_days):
            day_start = start_dt + timedelta(days=day_idx)
            day_df = generate_day_dataframe(
                profile=profile,
                day_index=day_idx,
                day_start=day_start,
                rng=rng,
                duration_seconds=seconds_per_day,
                inject_events=True,
            )
            mode = "w" if day_idx == 0 else "a"
            day_df.to_csv(child_csv, mode=mode, header=(day_idx == 0), index=False)
            vc = day_df["label"].value_counts()
            for cls in class_counts:
                class_counts[cls] += int(vc.get(cls, 0))
            total_rows += len(day_df)
        generated_files.append(str(child_csv.name))

    demo_path = None
    if include_demo and profiles:
        demo_file = out_dir / "demo_upload.csv"
        generate_demo_upload_csv(profiles[0], demo_file, seed=seed + 100)
        demo_path = str(demo_file.name)

    manifest = {
        "seed": seed,
        "num_children": num_children,
        "num_days": num_days,
        "seconds_per_day": seconds_per_day,
        "total_rows": total_rows,
        "label_source": "simulated",
        "class_counts": class_counts,
        "child_files": generated_files,
        "demo_upload_file": demo_path,
        "children": [p.to_metadata() for p in profiles],
    }
    (out_dir / "metadata.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate SafeNest synthetic 1 Hz wearable datasets.")
    parser.add_argument("--output-dir", type=Path, default=None)
    parser.add_argument("--children", type=int, default=12)
    parser.add_argument("--days", type=int, default=7)
    parser.add_argument("--seconds-per-day", type=int, default=86_400)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    manifest = generate_dataset(
        output_dir=args.output_dir,
        num_children=args.children,
        num_days=args.days,
        seconds_per_day=args.seconds_per_day,
        seed=args.seed,
    )
    print(
        f"Generated {manifest['num_children']} child CSVs x {manifest['num_days']} days "
        f"({manifest['total_rows']:,} rows). Class counts: {manifest['class_counts']}. "
        f"Demo file: {manifest['demo_upload_file']}"
    )


if __name__ == "__main__":
    main()
