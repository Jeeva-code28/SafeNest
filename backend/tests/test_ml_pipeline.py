from __future__ import annotations

from pathlib import Path

import pytest

from app.ml.baseline import CausalBaselineTracker
from app.ml.explainer import shap_to_plain_sentence
from app.ml.features import (
    BASE_FEATURE_COLUMNS,
    MODEL_FEATURE_COLUMNS,
    assert_no_forbidden_features,
    geofence_distance_meters,
)
from app.ml.generate_data import generate_dataset
from app.ml.inference import SafeNestPredictor
from app.ml.train_evaluate import train_and_evaluate
from app.services.safety_rules import evaluate_safety_rules


def test_forbidden_features_blocked():
    assert "label" not in BASE_FEATURE_COLUMNS
    assert "label_source" not in BASE_FEATURE_COLUMNS
    assert "label" not in MODEL_FEATURE_COLUMNS
    assert "label_source" not in MODEL_FEATURE_COLUMNS
    with pytest.raises(ValueError):
        assert_no_forbidden_features(["hr_mean", "label"])
    with pytest.raises(ValueError):
        assert_no_forbidden_features(["spo2_min", "label_source"])


def test_baseline_updates_only_from_safe_windows():
    tracker = CausalBaselineTracker()
    initial = tracker.get("child_01", age=7, activity="resting", hour=15)
    assert initial.is_default is True
    start_hr = initial.hr_median

    # Risky or band-not-worn windows must NEVER update baseline
    for _ in range(10):
        tracker.update_if_safe("child_01", 7, "resting", 15, "Warning", 145.0, 92.0, 38.2, True)
        tracker.update_if_safe("child_01", 7, "resting", 15, "Emergency", 180.0, 84.0, 39.5, True)
        tracker.update_if_safe("child_01", 7, "resting", 15, "Safe", 120.0, 98.0, 36.5, False)
    after_risky = tracker.get("child_01", 7, "resting", 15)
    assert after_risky.sample_count == 0
    assert after_risky.is_default is True
    assert after_risky.hr_median == start_hr

    # Safe worn windows DO update personal baseline
    for _ in range(8):
        tracker.update_if_safe("child_01", 7, "resting", 15, "Safe", 76.0, 99.0, 36.2, True)
    updated = tracker.get("child_01", 7, "resting", 15)
    assert updated.is_default is False
    assert updated.sample_count == 8
    assert updated.hr_median == pytest.approx(76.0, abs=0.5)


def test_safety_rules_override_and_band_not_worn_geofence():
    # Normal band not worn inside zone -> Warning, no immediate alert
    res = evaluate_safety_rules(
        {
            "sensor_contact": False,
            "geofence_distance": 0.0,
            "time_outside": 0.0,
            "speed": 0.0,
            "hr_mean": 200.0,  # ignored when band off
        },
        age=7,
    )
    assert not res.triggered
    assert res.severity == "Warning"
    assert res.reason == "Band not worn"
    assert not res.immediate_alert

    # Band not worn + far geofence emergency -> Emergency, immediate alert!
    res_geo = evaluate_safety_rules(
        {
            "sensor_contact": False,
            "geofence_distance": 750.0,
            "time_outside": 60.0,
            "speed": 1.2,
        },
        age=7,
    )
    assert res_geo.triggered
    assert res_geo.severity == "Emergency"
    assert res_geo.immediate_alert

    # Critical SpO2 -> Emergency, immediate alert
    res_spo2 = evaluate_safety_rules(
        {"sensor_contact": True, "spo2_min": 86.0, "hr_mean": 95.0, "skin_temp_mean": 36.4},
        age=7,
    )
    assert res_spo2.triggered
    assert res_spo2.severity == "Emergency"
    assert res_spo2.immediate_alert

    # Fall impact + stillness -> Emergency
    res_fall = evaluate_safety_rules(
        {
            "sensor_contact": True,
            "acc_max": 24.0,
            "jerk_max": 50.0,
            "stillness_after_impact": 0.85,
            "hr_mean": 110.0,
            "spo2_min": 97.0,
            "skin_temp_mean": 36.4,
        },
        age=7,
    )
    assert res_fall.triggered
    assert res_fall.severity == "Emergency"


def test_geofence_distance():
    zones = [{"latitude": 12.9716, "longitude": 77.5946, "radius_meters": 100.0, "active": True, "zone_type": "home"}]
    assert geofence_distance_meters(12.9716, 77.5946, zones) == 0.0
    assert geofence_distance_meters(12.9800, 77.5946, zones) > 700.0


def test_shap_plain_sentence():
    s = shap_to_plain_sentence(
        "Warning",
        [
            {"feature": "hr_diff_from_baseline", "value": 28.0, "contribution": 0.45},
            {"feature": "temp_diff", "value": 1.4, "contribution": 0.30},
        ],
    )
    assert s.endswith(".")
    assert "heart rate" in s.lower()
    assert "temperature" in s.lower()
    assert "shap" not in s.lower()


def test_loco_train_evaluate_and_inference(tmp_path: Path):
    data_dir = tmp_path / "data"
    art_dir = tmp_path / "artifacts"
    generate_dataset(output_dir=data_dir, num_children=3, num_days=1, seconds_per_day=7200, seed=7, include_demo=False)

    report = train_and_evaluate(
        data_dir=data_dir,
        artifacts_dir=art_dir,
        step_seconds=10,
        window_seconds=30,
        seed=7,
    )
    assert report["evaluation_protocol"] == "leave_one_child_out"
    assert report["num_children"] == 3
    assert "lightgbm" in report["models"]
    assert "random_forest" in report["models"]
    assert (art_dir / "safenest_bundle.joblib").exists()
    assert (art_dir / "evaluation_report.json").exists()
    assert (art_dir / "evaluation_summary.md").exists()

    predictor = SafeNestPredictor(bundle_path=art_dir / "safenest_bundle.joblib")
    assert predictor.is_loaded

    # Band not worn suppresses vitals and sets status=Warning, should_alert=False
    bnw = predictor.assess_window(
        {"sensor_contact": False, "geofence_distance": 0.0, "time_outside": 0.0, "speed": 0.0},
        age=7,
        consecutive_risky_before=5,
    )
    assert bnw.status == "Warning"
    assert bnw.reason == "Band not worn"
    assert bnw.should_alert is False
    assert bnw.suppress_vitals is True
