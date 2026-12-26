from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from app.ml.generate_data import CSV_COLUMNS, generate_dataset
from app.ml.validator import validate_csv_columns, validate_dataframe


def test_synthetic_generator_creates_all_classes_and_demo(tmp_path: Path):
    manifest = generate_dataset(
        output_dir=tmp_path,
        num_children=2,
        num_days=2,
        seconds_per_day=7200,
        seed=42,
        include_demo=True,
    )
    assert manifest["num_children"] == 2
    assert manifest["label_source"] == "simulated"
    assert manifest["class_counts"]["Safe"] > 0
    assert manifest["class_counts"]["Warning"] > 0
    assert manifest["class_counts"]["Emergency"] > 0

    meta = json.loads((tmp_path / "metadata.json").read_text(encoding="utf-8"))
    assert len(meta["children"]) == 2
    assert len(meta["children"][0]["zones"]) == 3

    df = pd.read_csv(tmp_path / "child_01.csv")
    assert list(df.columns) == CSV_COLUMNS
    assert (df["label_source"] == "simulated").all()

    demo_df = pd.read_csv(tmp_path / "demo_upload.csv")
    assert list(demo_df.columns) == CSV_COLUMNS
    assert set(demo_df["label"].unique()) == {"Safe", "Warning", "Emergency"}
    assert (demo_df["sensor_contact"] == 0).any()


def test_synthetic_generator_is_deterministic(tmp_path: Path):
    dir_a = tmp_path / "a"
    dir_b = tmp_path / "b"
    generate_dataset(output_dir=dir_a, num_children=1, num_days=1, seconds_per_day=600, seed=99, include_demo=False)
    generate_dataset(output_dir=dir_b, num_children=1, num_days=1, seconds_per_day=600, seed=99, include_demo=False)
    assert (dir_a / "child_01.csv").read_bytes() == (dir_b / "child_01.csv").read_bytes()


def test_validator_flags_missing_impossible_and_band_off():
    df = pd.DataFrame(
        [
            {
                "child_id": "c1",
                "timestamp": "2026-12-20T10:00:00Z",
                "age": 7,
                "heart_rate": 88,
                "spo2": 98,
                "skin_temp": 36.4,
                "acc_mean": 0.2,
                "acc_std": 0.08,
                "acc_max": 0.6,
                "jerk_max": 0.5,
                "gyro_mean": 0.1,
                "latitude": 12.97,
                "longitude": 77.59,
                "gps_valid": 1,
                "activity": "resting",
                "sensor_contact": 1,
                "label": "Safe",
                "label_source": "simulated",
            },
            {
                "child_id": "c1",
                "timestamp": "2026-12-20T10:00:01Z",
                "age": 7,
                "heart_rate": 450,  # impossible
                "spo2": 115,       # impossible
                "skin_temp": 36.4,
                "acc_mean": 0.2,
                "acc_std": 0.08,
                "acc_max": 0.6,
                "jerk_max": 0.5,
                "gyro_mean": 0.1,
                "latitude": 99.0,  # impossible lat
                "longitude": 77.59,
                "gps_valid": 1,
                "activity": "resting",
                "sensor_contact": 1,
                "label": "Safe",
                "label_source": "simulated",
            },
            {
                "child_id": "c1",
                "timestamp": "2026-12-20T10:00:02Z",
                "age": 7,
                "heart_rate": 90,
                "spo2": 98,
                "skin_temp": 36.4,
                "acc_mean": 0.1,
                "acc_std": 0.02,
                "acc_max": 0.2,
                "jerk_max": 0.1,
                "gyro_mean": 0.02,
                "latitude": 12.97,
                "longitude": 77.59,
                "gps_valid": 1,
                "activity": "resting",
                "sensor_contact": 0,  # band not worn
                "label": "Warning",
                "label_source": "simulated",
            },
            {
                "child_id": "c1",
                "timestamp": "2026-12-20T10:00:03Z",
                "age": 7,
                "heart_rate": np.nan,  # missing
                "spo2": 98,
                "skin_temp": 36.4,
                "acc_mean": 0.2,
                "acc_std": 0.08,
                "acc_max": 0.6,
                "jerk_max": 0.5,
                "gyro_mean": 0.1,
                "latitude": 12.97,
                "longitude": 77.59,
                "gps_valid": 1,
                "activity": "resting",
                "sensor_contact": 1,
                "label": "Safe",
                "label_source": "simulated",
            },
        ]
    )
    ok, missing = validate_csv_columns(list(df.columns), require_labels=True)
    assert ok and missing == []

    cleaned, summary = validate_dataframe(df)
    assert summary["total_rows"] == 4
    assert summary["valid_rows"] == 1
    assert summary["band_not_worn_rows"] == 1
    assert summary["impossible_value_rows"] == 1
    assert summary["missing_vital_rows"] == 1
    assert pd.isna(cleaned.loc[1, "heart_rate"])
    assert pd.isna(cleaned.loc[1, "spo2"])
    assert not bool(cleaned.loc[1, "gps_valid"])
    # Band-not-worn row has vitals nulled
    assert pd.isna(cleaned.loc[2, "heart_rate"])
    assert pd.isna(cleaned.loc[2, "spo2"])
    assert pd.isna(cleaned.loc[2, "skin_temp"])
