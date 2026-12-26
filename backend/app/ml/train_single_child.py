"""Train SafeNest on one child's CSV with a chronological holdout.

The standard train_evaluate module uses leave-one-child-out evaluation and is
not suitable for a single-child dataset. This entry point sorts raw samples,
evaluates on the latest 20% of windows, then fits the deployable bundle on all
available worn windows.
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, confusion_matrix

from app.ml.features import BASE_FEATURE_COLUMNS, MODEL_FEATURE_COLUMNS, stream_windows_from_csv
from app.ml.train_evaluate import (
    CLASSES,
    _fit_feature_pipeline,
    _make_lgbm,
    _subsample_safe_for_training,
    _transform_with_pipeline,
)


def train(input_csv: Path, artifacts_dir: Path, seed: int = 42) -> dict:
    raw = pd.read_csv(input_csv)
    required = {"timestamp", "child_id", "label", "sensor_contact"}
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"CSV is missing required columns: {missing}")
    raw["timestamp"] = pd.to_datetime(raw["timestamp"], utc=True, errors="coerce")
    raw = raw.dropna(subset=["timestamp"]).sort_values("timestamp", kind="stable")
    artifacts_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix="safenest_train_") as td:
        sorted_csv = Path(td) / "child_01.csv"
        raw.to_csv(sorted_csv, index=False)
        windows = stream_windows_from_csv(
            csv_path=str(sorted_csv), window_seconds=30, step_seconds=5,
            chunk_size=86_400, update_baseline_from_labels=False,
        )

    windows = windows[windows["target_label"].isin(CLASSES)].sort_values("window_start").reset_index(drop=True)
    if len(windows) < 30:
        raise ValueError(f"Only {len(windows)} labeled windows were created; at least 30 are required.")
    split = int(len(windows) * 0.8)
    train_df, test_df = windows.iloc[:split], windows.iloc[split:]
    train_worn = train_df[train_df["sensor_contact"].astype(bool)]
    test_worn = test_df[test_df["sensor_contact"].astype(bool)]
    if train_worn.empty or test_worn.empty:
        raise ValueError("Chronological split must contain worn sensor windows in both partitions.")

    X_train = train_worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y_train = train_worn["target_label"].map({c: i for i, c in enumerate(CLASSES)}).to_numpy(dtype=np.int32)
    X_test = test_worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y_test = test_worn["target_label"].to_numpy()
    X_fit, y_fit = _subsample_safe_for_training(X_train, y_train, seed=seed)
    imputer, scaler, iso, X_fit_full = _fit_feature_pipeline(X_fit, y_fit, seed=seed)
    model = _make_lgbm(seed=seed)
    model.fit(X_fit_full, y_fit)
    preds = np.asarray(CLASSES)[model.predict(_transform_with_pipeline(X_test, imputer, scaler, iso))]
    report = {
        "evaluation_protocol": "chronological_holdout",
        "train_fraction": 0.8,
        "raw_rows": int(len(raw)),
        "total_windows": int(len(windows)),
        "train_windows": int(len(train_df)),
        "test_windows": int(len(test_df)),
        "train_worn_windows": int(len(train_worn)),
        "test_worn_windows": int(len(test_worn)),
        "feature_columns": list(MODEL_FEATURE_COLUMNS),
        "classes": list(CLASSES),
        "classification_report": classification_report(y_test, preds, labels=list(CLASSES), output_dict=True, zero_division=0),
        "confusion_matrix": {"labels": list(CLASSES), "matrix": confusion_matrix(y_test, preds, labels=list(CLASSES)).tolist()},
    }

    all_worn = windows[windows["sensor_contact"].astype(bool)]
    X_all = all_worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y_all = all_worn["target_label"].map({c: i for i, c in enumerate(CLASSES)}).to_numpy(dtype=np.int32)
    X_final, y_final = _subsample_safe_for_training(X_all, y_all, seed=seed)
    final_imputer, final_scaler, final_iso, X_final_full = _fit_feature_pipeline(X_final, y_final, seed=seed)
    final_model = _make_lgbm(seed=seed)
    final_model.fit(X_final_full, y_final)
    bundle = {
        "feature_columns": list(MODEL_FEATURE_COLUMNS),
        "base_feature_columns": list(BASE_FEATURE_COLUMNS),
        "classes": list(CLASSES),
        "imputer": final_imputer,
        "scaler": final_scaler,
        "isolation_forest": final_iso,
        "lightgbm": final_model,
        "primary_model": "lightgbm",
        "window_seconds": 30,
        "step_seconds": 5,
        "trained_children": sorted(windows["child_id"].unique().tolist()),
        "training_protocol": "single_child_full_dataset",
    }
    joblib.dump(bundle, artifacts_dir / "safenest_bundle.joblib")
    (artifacts_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    summary = ["# SafeNest Single-Child Training", "", f"- Raw rows: {len(raw):,}", f"- Labeled windows: {len(windows):,}", f"- Holdout: latest 20% of windows ({len(test_df):,})", "", "## Chronological holdout classification report", "", "```json", json.dumps(report["classification_report"], indent=2), "```", ""]
    (artifacts_dir / "evaluation_summary.md").write_text("\n".join(summary), encoding="utf-8")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    result = train(args.input, args.artifacts_dir, args.seed)
    print(json.dumps({"windows": result["total_windows"], "holdout": result["test_windows"], "artifacts_dir": str(args.artifacts_dir)}, indent=2))


if __name__ == "__main__":
    main()
