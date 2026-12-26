"""Leave-One-Child-Out (LOCO) training & evaluation pipeline for SafeNest.

Trains:
  - SimpleImputer + StandardScaler (fit on training children only)
  - IsolationForest anomaly detector (fit on Safe training windows only)
  - LightGBM multi-class classifier (Safe / Warning / Emergency)
  - RandomForest multi-class classifier (comparison baseline)

Evaluates with zero leakage across children:
  - Per-class precision, recall, F1
  - Confusion matrix
  - False alarms per hour
  - Detection delay (seconds)
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.metrics import confusion_matrix, precision_recall_fscore_support
from sklearn.preprocessing import StandardScaler

from app.core.config import get_settings, load_safety_rules
from app.ml.features import (
    BASE_FEATURE_COLUMNS,
    MODEL_FEATURE_COLUMNS,
    assert_no_forbidden_features,
    stream_windows_from_csv,
)
from app.services.safety_rules import evaluate_safety_rules

CLASSES: tuple[str, ...] = ("Safe", "Warning", "Emergency")
CLASS_TO_IDX: dict[str, int] = {c: i for i, c in enumerate(CLASSES)}
IDX_TO_CLASS: dict[int, str] = {i: c for i, c in enumerate(CLASSES)}


def _build_window_dataset(data_dir: Path, step_seconds: int = 5, window_seconds: int = 30) -> pd.DataFrame:
    metadata_path = data_dir / "metadata.json"
    zones_by_child: dict[str, list[dict[str, Any]]] = {}
    if metadata_path.exists():
        meta = json.loads(metadata_path.read_text(encoding="utf-8"))
        for c in meta.get("children", []):
            zones_by_child[c["child_id"]] = c.get("zones", [])

    child_files = sorted(p for p in data_dir.glob("child_*.csv"))
    if not child_files:
        raise FileNotFoundError(f"No child_*.csv files found in {data_dir}")

    frames: list[pd.DataFrame] = []
    for idx, csv_path in enumerate(child_files, start=1):
        t_c = time.perf_counter()
        cid = csv_path.stem
        df_w = stream_windows_from_csv(
            csv_path=str(csv_path),
            zones=zones_by_child.get(cid),
            window_seconds=window_seconds,
            step_seconds=step_seconds,
            chunk_size=86_400,
            update_baseline_from_labels=False,
        )
        print(f"  Windowed {cid} ({idx}/{len(child_files)}): {len(df_w):,} windows in {time.perf_counter() - t_c:.1f}s", flush=True)
        frames.append(df_w)

    full = pd.concat(frames, ignore_index=True)
    full = full[full["target_label"].isin(CLASSES)].reset_index(drop=True)
    return full


def _fit_feature_pipeline(
    X_base_train: np.ndarray,
    y_train: np.ndarray,
    seed: int = 42,
) -> tuple[SimpleImputer, StandardScaler, IsolationForest, np.ndarray]:
    imputer = SimpleImputer(strategy="median")
    X_imp = imputer.fit_transform(X_base_train)

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_imp)

    # Fit IsolationForest on Safe training windows only (cap for speed on huge datasets)
    safe_mask = y_train == CLASS_TO_IDX["Safe"]
    X_safe = X_scaled[safe_mask] if safe_mask.any() else X_scaled
    rng = np.random.default_rng(seed)
    if len(X_safe) > 25_000:
        idx = rng.choice(len(X_safe), size=25_000, replace=False)
        X_iso_fit = X_safe[idx]
    else:
        X_iso_fit = X_safe

    iso = IsolationForest(
        n_estimators=80,
        max_samples=256,
        contamination=0.03,
        random_state=seed,
        n_jobs=-1,
    )
    iso.fit(X_iso_fit)

    # Anomaly score: higher = more anomalous
    anom_train = -iso.decision_function(X_scaled)
    X_full_train = np.column_stack([X_imp, anom_train])
    return imputer, scaler, iso, X_full_train


def _transform_with_pipeline(
    X_base: np.ndarray,
    imputer: SimpleImputer,
    scaler: StandardScaler,
    iso: IsolationForest,
) -> np.ndarray:
    X_imp = imputer.transform(X_base)
    X_scaled = scaler.transform(X_imp)
    anom = -iso.decision_function(X_scaled)
    return np.column_stack([X_imp, anom])


def _subsample_safe_for_training(
    X: np.ndarray,
    y: np.ndarray,
    max_safe_ratio: float = 8.0,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """Keep all risky windows and downsample excessive Safe windows during training only."""
    risky_idx = np.flatnonzero(y != CLASS_TO_IDX["Safe"])
    safe_idx = np.flatnonzero(y == CLASS_TO_IDX["Safe"])
    cap = max(2000, int(len(risky_idx) * max_safe_ratio))
    if len(safe_idx) <= cap:
        return X, y
    rng = np.random.default_rng(seed)
    chosen_safe = rng.choice(safe_idx, size=cap, replace=False)
    keep = np.sort(np.concatenate([risky_idx, chosen_safe]))
    return X[keep], y[keep]


def _simulate_alert_metrics(
    test_df: pd.DataFrame,
    raw_model_preds: np.ndarray,
    rules: dict[str, Any],
    step_seconds: int = 5,
) -> dict[str, Any]:
    """Simulate real-time policy: safety rules override model & alert immediately;
    model-driven alerts require 3 consecutive risky windows; band-not-worn skips vitals.
    """
    n_needed = int(rules["alert_policy"]["consecutive_risky_windows_for_alert"])
    final_preds: list[str] = []
    alert_flags = np.zeros(len(test_df), dtype=bool)
    consecutive_risky = 0
    prev_alert_active = False

    # Extract lightweight numpy/python arrays for fast iteration
    sensor_contact_arr = test_df["sensor_contact"].to_numpy(dtype=bool)
    age_arr = test_df["age"].to_numpy(dtype=np.float64)
    hr_arr = test_df["hr_mean"].to_numpy(dtype=np.float64)
    spo2_arr = test_df["spo2_min"].to_numpy(dtype=np.float64)
    temp_arr = test_df["skin_temp_mean"].to_numpy(dtype=np.float64)
    acc_arr = test_df["acc_max"].to_numpy(dtype=np.float64)
    jerk_arr = test_df["jerk_max"].to_numpy(dtype=np.float64)
    still_arr = test_df["stillness_after_impact"].to_numpy(dtype=np.float64)
    geo_arr = test_df["geofence_distance"].to_numpy(dtype=np.float64)
    tout_arr = test_df["time_outside"].to_numpy(dtype=np.float64)
    spd_arr = test_df["speed"].to_numpy(dtype=np.float64)
    y_true = test_df["target_label"].to_numpy(dtype=str)

    false_alarm_events = 0

    for i in range(len(test_df)):
        win_feat = {
            "sensor_contact": bool(sensor_contact_arr[i]),
            "hr_mean": None if not np.isfinite(hr_arr[i]) else float(hr_arr[i]),
            "spo2_min": None if not np.isfinite(spo2_arr[i]) else float(spo2_arr[i]),
            "skin_temp_mean": None if not np.isfinite(temp_arr[i]) else float(temp_arr[i]),
            "acc_max": None if not np.isfinite(acc_arr[i]) else float(acc_arr[i]),
            "jerk_max": None if not np.isfinite(jerk_arr[i]) else float(jerk_arr[i]),
            "stillness_after_impact": None if not np.isfinite(still_arr[i]) else float(still_arr[i]),
            "geofence_distance": float(geo_arr[i]),
            "time_outside": float(tout_arr[i]),
            "speed": float(spd_arr[i]),
        }
        rule_res = evaluate_safety_rules(win_feat, age=float(age_arr[i]), rules=rules)

        alert_now = False
        model_status = IDX_TO_CLASS[int(raw_model_preds[i])]
        if rule_res.triggered and rule_res.severity == "Emergency":
            status = "Emergency"
            consecutive_risky += 1
            alert_now = True
        elif not bool(sensor_contact_arr[i]):
            status = "Warning"
            consecutive_risky = 0
            alert_now = False
        elif rule_res.triggered and model_status != "Emergency":
            status = str(rule_res.severity)
            consecutive_risky += 1
            alert_now = True
        else:
            status = model_status
            if status in {"Warning", "Emergency"}:
                consecutive_risky += 1
                if consecutive_risky >= n_needed:
                    alert_now = True
            else:
                consecutive_risky = 0

        final_preds.append(status)
        alert_flags[i] = alert_now
        if alert_now and not prev_alert_active and y_true[i] == "Safe":
            false_alarm_events += 1
        prev_alert_active = alert_now

    # Compute detection delay for contiguous true Warning/Emergency episodes
    delays_sec: list[float] = []
    i = 0
    n = len(y_true)
    while i < n:
        if y_true[i] in {"Warning", "Emergency"}:
            # Skip pure band-not-worn Warning episodes (policy: alert_id is null unless location emergency)
            start = i
            while i < n and y_true[i] in {"Warning", "Emergency"}:
                i += 1
            end = i
            if bool(sensor_contact_arr[start:end].any()) or (geo_arr[start:end] >= float(rules["location_rules"]["geofence_distance_emergency_meters"])).any():
                hit_rel = np.flatnonzero(alert_flags[start:end])
                if len(hit_rel) > 0:
                    delays_sec.append(float(hit_rel[0] * step_seconds))
        else:
            i += 1

    hours = max((len(test_df) * step_seconds) / 3600.0, 1e-6)
    return {
        "final_preds": final_preds,
        "false_alarm_events": false_alarm_events,
        "monitored_hours": hours,
        "detection_delays_sec": delays_sec,
    }


def _aggregate_metrics(
    y_true: list[str],
    y_pred: list[str],
    false_alarm_events: int,
    monitored_hours: float,
    delays_sec: list[float],
) -> dict[str, Any]:
    prec, rec, f1, sup = precision_recall_fscore_support(
        y_true,
        y_pred,
        labels=list(CLASSES),
        zero_division=0,
    )
    cm = confusion_matrix(y_true, y_pred, labels=list(CLASSES)).tolist()
    per_class = {
        cls: {
            "precision": round(float(prec[idx]), 4),
            "recall": round(float(rec[idx]), 4),
            "f1": round(float(f1[idx]), 4),
            "support": int(sup[idx]),
        }
        for idx, cls in enumerate(CLASSES)
    }
    return {
        "per_class": per_class,
        "macro_f1": round(float(np.mean(f1)), 4),
        "confusion_matrix": {
            "labels": list(CLASSES),
            "matrix": cm,
        },
        "false_alarms_total": int(false_alarm_events),
        "monitored_hours": round(float(monitored_hours), 2),
        "false_alarms_per_hour": round(float(false_alarm_events / max(monitored_hours, 1e-6)), 4),
        "detection_delay_seconds": {
            "detected_events": len(delays_sec),
            "mean": round(float(np.mean(delays_sec)), 2) if delays_sec else None,
            "median": round(float(np.median(delays_sec)), 2) if delays_sec else None,
            "p95": round(float(np.percentile(delays_sec, 95)), 2) if delays_sec else None,
        },
    }


def _make_lgbm(seed: int = 42) -> LGBMClassifier:
    return LGBMClassifier(
        objective="multiclass",
        num_class=3,
        n_estimators=160,
        learning_rate=0.06,
        num_leaves=31,
        subsample_for_bin=50_000,
        class_weight="balanced",
        random_state=seed,
        n_jobs=-1,
        verbose=-1,
    )


def _make_rf(seed: int = 42) -> RandomForestClassifier:
    return RandomForestClassifier(
        n_estimators=120,
        max_depth=16,
        min_samples_leaf=2,
        class_weight="balanced_subsample",
        random_state=seed,
        n_jobs=-1,
    )


def train_and_evaluate(
    data_dir: Path | None = None,
    artifacts_dir: Path | None = None,
    step_seconds: int = 5,
    window_seconds: int = 30,
    seed: int = 42,
    max_safe_ratio: float = 8.0,
) -> dict[str, Any]:
    assert_no_forbidden_features(BASE_FEATURE_COLUMNS)
    assert_no_forbidden_features(MODEL_FEATURE_COLUMNS)

    settings = get_settings()
    rules = load_safety_rules()
    d_dir = data_dir or settings.synthetic_path
    a_dir = artifacts_dir or settings.artifacts_path
    a_dir.mkdir(parents=True, exist_ok=True)

    t0 = time.perf_counter()
    print(f"Building windowed dataset from {d_dir} ...")
    df = _build_window_dataset(d_dir, step_seconds=step_seconds, window_seconds=window_seconds)
    children = sorted(df["child_id"].unique().tolist())
    print(f"Loaded {len(df):,} windows across {len(children)} children in {time.perf_counter() - t0:.1f}s")

    # Separate worn windows (vital-sign models never train on band-not-worn rows)
    model_results: dict[str, dict[str, Any]] = {
        "lightgbm": {"y_true": [], "y_pred": [], "fa": 0, "hours": 0.0, "delays": []},
        "random_forest": {"y_true": [], "y_pred": [], "fa": 0, "hours": 0.0, "delays": []},
    }
    raw_model_results: dict[str, dict[str, Any]] = {
        "lightgbm": {"y_true": [], "y_pred": []},
        "random_forest": {"y_true": [], "y_pred": []},
    }

    for fold_idx, test_child in enumerate(children):
        fold_start = time.perf_counter()
        train_df = df[(df["child_id"] != test_child) & (df["sensor_contact"] == True)]
        test_df = df[df["child_id"] == test_child].reset_index(drop=True)

        X_train_base = train_df[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
        y_train = train_df["target_label"].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
        X_test_base = test_df[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
        y_test_str = test_df["target_label"].tolist()

        # Subsample excess Safe windows BEFORE scoring IsolationForest on training rows
        # (evaluation ALWAYS scores 100% of test child windows!)
        X_fit_base, y_fit = _subsample_safe_for_training(X_train_base, y_train, max_safe_ratio=max_safe_ratio, seed=seed + fold_idx)
        imputer, scaler, iso, X_fit = _fit_feature_pipeline(X_fit_base, y_fit, seed=seed + fold_idx)
        X_test_full = _transform_with_pipeline(X_test_base, imputer, scaler, iso)

        lgbm = _make_lgbm(seed=seed + fold_idx)
        lgbm.fit(X_fit, y_fit)
        lgbm_preds = lgbm.predict(X_test_full)

        rf = _make_rf(seed=seed + fold_idx)
        rf.fit(X_fit, y_fit)
        rf_preds = rf.predict(X_test_full)

        worn_mask = test_df["sensor_contact"].to_numpy(dtype=bool)
        for name, preds in (("lightgbm", lgbm_preds), ("random_forest", rf_preds)):
            raw_model_results[name]["y_true"].extend(np.asarray(y_test_str)[worn_mask].tolist())
            raw_model_results[name]["y_pred"].extend([IDX_TO_CLASS[int(p)] for p in preds[worn_mask]])

            sim = _simulate_alert_metrics(test_df, preds, rules=rules, step_seconds=step_seconds)
            model_results[name]["y_true"].extend(y_test_str)
            model_results[name]["y_pred"].extend(sim["final_preds"])
            model_results[name]["fa"] += sim["false_alarm_events"]
            model_results[name]["hours"] += sim["monitored_hours"]
            model_results[name]["delays"].extend(sim["detection_delays_sec"])

        print(f"  LOCO fold {fold_idx + 1}/{len(children)} (held out {test_child}) done in {time.perf_counter() - fold_start:.1f}s", flush=True)

    # Compute overall LOCO metrics (system = ML + safety rules + 3-window persistence, and raw ML-only)
    report: dict[str, Any] = {
        "evaluation_protocol": "leave_one_child_out",
        "num_children": len(children),
        "children": children,
        "total_windows": int(len(df)),
        "window_seconds": window_seconds,
        "step_seconds": step_seconds,
        "feature_columns": list(MODEL_FEATURE_COLUMNS),
        "forbidden_columns_excluded": ["label", "label_source"],
        "models": {},
        "raw_ml_only": {},
    }

    for name in ("lightgbm", "random_forest"):
        res = model_results[name]
        report["models"][name] = _aggregate_metrics(
            res["y_true"], res["y_pred"], res["fa"], res["hours"], res["delays"]
        )
        raw_res = raw_model_results[name]
        prec, rec, f1, sup = precision_recall_fscore_support(
            raw_res["y_true"], raw_res["y_pred"], labels=list(CLASSES), zero_division=0
        )
        report["raw_ml_only"][name] = {
            "per_class": {
                cls: {
                    "precision": round(float(prec[i]), 4),
                    "recall": round(float(rec[i]), 4),
                    "f1": round(float(f1[i]), 4),
                    "support": int(sup[i]),
                }
                for i, cls in enumerate(CLASSES)
            },
            "macro_f1": round(float(np.mean(f1)), 4),
            "confusion_matrix": {
                "labels": list(CLASSES),
                "matrix": confusion_matrix(raw_res["y_true"], raw_res["y_pred"], labels=list(CLASSES)).tolist(),
            },
        }

    # Fit final production artifacts on all children's worn windows
    print("Fitting final production artifacts on all worn training windows ...", flush=True)
    worn_df = df[df["sensor_contact"] == True]
    X_all_base = worn_df[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y_all = worn_df["target_label"].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    X_fit_all_base, y_fit_all = _subsample_safe_for_training(X_all_base, y_all, max_safe_ratio=max_safe_ratio, seed=seed)
    imputer, scaler, iso, X_fit_all = _fit_feature_pipeline(X_fit_all_base, y_fit_all, seed=seed)

    final_lgbm = _make_lgbm(seed=seed)
    final_lgbm.fit(X_fit_all, y_fit_all)

    final_rf = _make_rf(seed=seed)
    final_rf.fit(X_fit_all, y_fit_all)

    bundle = {
        "feature_columns": list(MODEL_FEATURE_COLUMNS),
        "base_feature_columns": list(BASE_FEATURE_COLUMNS),
        "classes": list(CLASSES),
        "imputer": imputer,
        "scaler": scaler,
        "isolation_forest": iso,
        "lightgbm": final_lgbm,
        "random_forest": final_rf,
        "primary_model": "lightgbm",
        "window_seconds": window_seconds,
        "step_seconds": step_seconds,
        "trained_children": children,
    }
    bundle_path = a_dir / "safenest_bundle.joblib"
    joblib.dump(bundle, bundle_path)

    (a_dir / "evaluation_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (a_dir / "evaluation_summary.md").write_text(_render_markdown_summary(report), encoding="utf-8")
    print(f"Saved model bundle to {bundle_path} and evaluation report to {a_dir / 'evaluation_report.json'}")
    return report


def _render_markdown_summary(report: dict[str, Any]) -> str:
    lines = [
        "# SafeNest LOCO Evaluation Summary",
        "",
        f"- **Protocol**: Leave-One-Child-Out ({report['num_children']} children, {report['total_windows']:,} windows)",
        f"- **Windows**: {report['window_seconds']} s length, {report['step_seconds']} s step",
        f"- **Features**: `{', '.join(report['feature_columns'])}`",
        f"- **Excluded targets**: `{', '.join(report['forbidden_columns_excluded'])}`",
        "",
        "## System Performance (Model + Safety Rules + 3-Window Persistence)",
        "",
    ]
    for model_name, metrics in report["models"].items():
        lines.append(f"### {model_name.replace('_', ' ').title()}")
        lines.append("")
        lines.append("| Class | Precision | Recall | F1 | Support |")
        lines.append("| --- | ---: | ---: | ---: | ---: |")
        for cls in CLASSES:
            c = metrics["per_class"][cls]
            lines.append(f"| {cls} | {c['precision']:.4f} | {c['recall']:.4f} | {c['f1']:.4f} | {c['support']:,} |")
        dd = metrics["detection_delay_seconds"]
        lines.append("")
        lines.append(f"- **Macro F1**: {metrics['macro_f1']:.4f}")
        lines.append(f"- **False Alarms / Hour**: {metrics['false_alarms_per_hour']:.4f} ({metrics['false_alarms_total']} total over {metrics['monitored_hours']:.1f} h)")
        lines.append(f"- **Detection Delay (s)**: mean={dd['mean']}, median={dd['median']}, p95={dd['p95']} (n={dd['detected_events']} events)")
        cm = metrics["confusion_matrix"]
        lines.append("")
        lines.append("Confusion Matrix (rows=true, cols=predicted):")
        lines.append("")
        lines.append("| True \\ Pred | Safe | Warning | Emergency |")
        lines.append("| --- | ---: | ---: | ---: |")
        for r_idx, lbl in enumerate(cm["labels"]):
            row = cm["matrix"][r_idx]
            lines.append(f"| {lbl} | {row[0]:,} | {row[1]:,} | {row[2]:,} |")
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Train and LOCO-evaluate SafeNest ML models.")
    parser.add_argument("--data-dir", type=Path, default=None)
    parser.add_argument("--artifacts-dir", type=Path, default=None)
    parser.add_argument("--step-seconds", type=int, default=5)
    parser.add_argument("--window-seconds", type=int, default=30)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    train_and_evaluate(
        data_dir=args.data_dir,
        artifacts_dir=args.artifacts_dir,
        step_seconds=args.step_seconds,
        window_seconds=args.window_seconds,
        seed=args.seed,
    )


if __name__ == "__main__":
    main()
