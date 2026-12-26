"""Child-wise class-weight and probability-threshold tuning.

Child 01 is deliberately excluded. Children 02-07 train, 08-09 tune weights
and thresholds, and 10-12 provide the final child-wise validation. No test CSV
is read by this module.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from lightgbm import LGBMClassifier
from sklearn.metrics import classification_report, confusion_matrix
from sklearn.utils.class_weight import compute_class_weight

from app.core.config import load_safety_rules
from app.ml.features import BASE_FEATURE_COLUMNS, MODEL_FEATURE_COLUMNS, stream_windows_from_csv
from app.ml.train_evaluate import (
    CLASSES,
    CLASS_TO_IDX,
    _fit_feature_pipeline,
    _make_lgbm,
    _simulate_alert_metrics,
    _subsample_safe_for_training,
    _transform_with_pipeline,
)
from app.services.safety_rules import evaluate_safety_rules

TRAIN_CHILDREN = [f"child_{i:02d}" for i in range(2, 8)]
TUNE_CHILDREN = ["child_08", "child_09"]
VALIDATION_CHILDREN = ["child_10", "child_11", "child_12"]


def _build_children(data_dir: Path, child_ids: list[str], chunk_size: int = 86_400) -> pd.DataFrame:
    meta_path = data_dir / "metadata.json"
    metadata = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
    zones = {c["child_id"]: c.get("zones", []) for c in metadata.get("children", [])}
    for child_id in child_ids:
        if not (data_dir / f"{child_id}.csv").exists():
            raise FileNotFoundError(f"Missing child-wise training file: {data_dir / f'{child_id}.csv'}")
    frames: dict[str, pd.DataFrame] = {}
    cache_dir = data_dir.parent.parent / "artifacts" / "childwise_window_cache"
    cache_dir.mkdir(parents=True, exist_ok=True)
    missing_ids: list[str] = []
    for child_id in child_ids:
        cache_path = cache_dir / f"{child_id}.pkl"
        if cache_path.exists():
            frames[child_id] = pd.read_pickle(cache_path)
            print(f"  Loaded cached windows for {child_id}: {len(frames[child_id]):,}", flush=True)
        else:
            missing_ids.append(child_id)
    if missing_ids:
        with ProcessPoolExecutor(max_workers=min(4, len(missing_ids))) as pool:
            futures = {
                pool.submit(_window_one_child, str(data_dir / f"{child_id}.csv"), zones.get(child_id), chunk_size): child_id
                for child_id in missing_ids
            }
            for done_idx, future in enumerate(as_completed(futures), 1):
                child_id = futures[future]
                frame, elapsed = future.result()
                frames[child_id] = frame
                frame.to_pickle(cache_dir / f"{child_id}.pkl")
                print(f"  Windowed {child_id} ({done_idx}/{len(missing_ids)}): {len(frame):,} windows in {elapsed:.1f}s", flush=True)
    frames = [frames[child_id] for child_id in child_ids]
    result = pd.concat(frames, ignore_index=True)
    result["window_start"] = pd.to_datetime(result["window_start"], utc=True)
    return result.sort_values(["child_id", "window_start"]).reset_index(drop=True)


def _window_one_child(path: str, child_zones: list[dict[str, Any]] | None, chunk_size: int) -> tuple[pd.DataFrame, float]:
    start = time.perf_counter()
    frame = stream_windows_from_csv(
        csv_path=path, zones=child_zones, window_seconds=30,
        step_seconds=5, chunk_size=chunk_size, update_baseline_from_labels=False,
    )
    frame = frame[frame["target_label"].isin(CLASSES)].copy()
    return frame, time.perf_counter() - start


def _make_weighted_model(class_weights: dict[int, float] | str, seed: int = 42) -> LGBMClassifier:
    model = _make_lgbm(seed=seed)
    model.set_params(class_weight=class_weights)
    return model


def _threshold_predict(probabilities: np.ndarray, warning_threshold: float, emergency_threshold: float) -> np.ndarray:
    pred = np.full(len(probabilities), CLASS_TO_IDX["Safe"], dtype=np.int32)
    pred[probabilities[:, CLASS_TO_IDX["Warning"]] >= warning_threshold] = CLASS_TO_IDX["Warning"]
    pred[probabilities[:, CLASS_TO_IDX["Emergency"]] >= emergency_threshold] = CLASS_TO_IDX["Emergency"]
    return pred


def _choose_thresholds(y_true: np.ndarray, probs: np.ndarray) -> tuple[dict[str, float], dict[str, Any]]:
    # A modest fixed grid avoids tuning thresholds to individual examples.
    grid = np.arange(0.05, 0.951, 0.05)
    best: tuple[float, float, float, dict[str, Any]] | None = None
    for w_threshold in grid:
        for e_threshold in grid:
            pred = _threshold_predict(probs, float(w_threshold), float(e_threshold))
            counts = np.bincount(y_true * 3 + pred, minlength=9).reshape(3, 3)
            metrics: dict[str, Any] = {}
            for idx, name in enumerate(CLASSES):
                tp = int(counts[idx, idx])
                support = int(counts[idx].sum())
                predicted = int(counts[:, idx].sum())
                precision = tp / predicted if predicted else 0.0
                recall = tp / support if support else 0.0
                f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
                metrics[name] = {"precision": precision, "recall": recall, "f1-score": f1, "support": support}
            if metrics["Emergency"]["recall"] < 0.95 or metrics["Warning"]["recall"] < 0.70:
                continue
            # Prioritize risky-class F1 while preserving the explicit recall floors.
            objective = (metrics["Warning"]["f1-score"] + metrics["Emergency"]["f1-score"]) / 2
            candidate = (objective, float(w_threshold), float(e_threshold), metrics)
            if best is None or candidate[0] > best[0]:
                best = candidate
    if best is None:
        raise RuntimeError("No threshold pair meets Warning recall >= 0.70 and Emergency recall >= 0.95 on tuning children.")
    return {"Warning": best[1], "Emergency": best[2]}, {
        "tuning_risk_macro_f1": best[0],
        "classification_report": best[3],
    }


def _class_report(y: np.ndarray, pred: np.ndarray) -> dict[str, Any]:
    y_names = np.asarray(CLASSES, dtype=object)[y.astype(int)] if np.issubdtype(np.asarray(y).dtype, np.number) else y
    pred_names = np.asarray(CLASSES, dtype=object)[pred.astype(int)] if np.issubdtype(np.asarray(pred).dtype, np.number) else pred
    return {
        "classification_report": classification_report(y_names, pred_names, labels=list(CLASSES), output_dict=True, zero_division=0),
        "confusion_matrix": {"labels": list(CLASSES), "matrix": confusion_matrix(y_names, pred_names, labels=list(CLASSES)).tolist()},
    }


def _emergency_events(df: pd.DataFrame, alert_flags: np.ndarray, step_seconds: int = 5) -> dict[str, Any]:
    labels = df["target_label"].to_numpy(dtype=str)
    is_emergency = labels == "Emergency"
    starts = np.flatnonzero(is_emergency & np.r_[True, ~is_emergency[:-1]])
    ends = np.flatnonzero(is_emergency & np.r_[~is_emergency[1:], True]) + 1
    delays: list[float] = []
    missed = 0
    for start, end in zip(starts, ends):
        hits = np.flatnonzero(alert_flags[start:end])
        if not len(hits):
            missed += 1
        else:
            delays.append(float(hits[0] * step_seconds))
    return {
        "emergency_events": int(len(starts)),
        "missed_emergencies": int(missed),
        "detected_emergencies": int(len(starts) - missed),
        "detection_delay_seconds": {
            "mean": float(np.mean(delays)) if delays else None,
            "median": float(np.median(delays)) if delays else None,
            "p95": float(np.percentile(delays, 95)) if delays else None,
            "detected_events": len(delays),
        },
    }


def _system_evaluation(df: pd.DataFrame, raw_preds: np.ndarray, rules: dict[str, Any]) -> dict[str, Any]:
    final_labels: list[str] = []
    alert_flags: list[bool] = []
    false_event_rows: list[dict[str, str]] = []
    false_events = 0
    hours = 0.0
    for child_id, child in df.groupby("child_id", sort=False):
        child = child.reset_index(drop=True)
        loc = np.flatnonzero(df["child_id"].to_numpy() == child_id)
        sim = _simulate_alert_metrics(child, raw_preds[loc], rules=rules, step_seconds=5)
        child_flags = np.asarray(sim["alert_flags"] if "alert_flags" in sim else [], dtype=bool)
        # The existing simulator exposes event totals but not flags; reconstruct flags
        # by applying its policy once through a local copy below when needed.
        if len(child_flags) == 0:
            child_flags = _simulate_flags(child, raw_preds[loc], rules)
        final_labels.extend(sim["final_preds"])
        alert_flags.extend(child_flags.tolist())
        false_events += int(sim["false_alarm_events"])
        hours += float(sim["monitored_hours"])
        y = child["target_label"].to_numpy(dtype=str)
        pred_status = np.asarray(CLASSES)[raw_preds[loc]]
        previous = False
        for i, active in enumerate(child_flags):
            if bool(active) and not previous and y[i] == "Safe":
                row = child.iloc[i]
                rule_res = evaluate_safety_rules(_rule_features(row), age=float(row["age"]), rules=rules)
                source = f"safety:{rule_res.rule_name}" if rule_res.triggered else f"model:{pred_status[i]}"
                false_event_rows.append({"activity": str(row["activity"]), "source": source})
            previous = bool(active)
    final_arr = np.asarray(final_labels, dtype=str)
    truth_arr = df["target_label"].to_numpy(dtype=str)
    flags_arr = np.asarray(alert_flags, dtype=bool)
    activity_counts: dict[str, int] = {}
    source_counts: dict[str, int] = {}
    for row in false_event_rows:
        activity_counts[row["activity"]] = activity_counts.get(row["activity"], 0) + 1
        source_counts[row["source"]] = source_counts.get(row["source"], 0) + 1
    emergency = _emergency_events(df, flags_arr)
    return {
        "confusion_matrix": {"labels": list(CLASSES), "matrix": confusion_matrix(truth_arr, final_arr, labels=list(CLASSES)).tolist()},
        "false_alert_events": false_events,
        "monitored_hours": hours,
        "false_alerts_per_hour": false_events / max(hours, 1e-9),
        **emergency,
        "false_positive_alerts_by_activity": activity_counts,
        "false_positive_alerts_by_source": source_counts,
    }


def _rule_features(row: pd.Series) -> dict[str, Any]:
    keys = ["sensor_contact", "hr_mean", "spo2_min", "skin_temp_mean", "acc_max", "jerk_max", "stillness_after_impact", "geofence_distance", "time_outside", "speed"]
    return {key: (None if pd.isna(row[key]) else row[key]) for key in keys}


def _simulate_flags(df: pd.DataFrame, raw_preds: np.ndarray, rules: dict[str, Any]) -> np.ndarray:
    n_needed = int(rules["alert_policy"]["consecutive_risky_windows_for_alert"])
    flags = np.zeros(len(df), dtype=bool)
    consecutive = 0
    for i, (_, row) in enumerate(df.iterrows()):
        rule = evaluate_safety_rules(_rule_features(row), age=float(row["age"]), rules=rules)
        predicted = CLASSES[int(raw_preds[i])]
        contact = bool(row["sensor_contact"])
        if rule.triggered and rule.severity == "Emergency":
            consecutive += 1
            flags[i] = True
        elif not contact:
            consecutive = 0
        elif rule.triggered:
            consecutive += 1
            flags[i] = True
        elif predicted in {"Warning", "Emergency"}:
            consecutive += 1
            flags[i] = consecutive >= n_needed
        else:
            consecutive = 0
    return flags


def _score_group(model: LGBMClassifier, df: pd.DataFrame, imputer: Any, scaler: Any, iso: Any) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    X = df[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    full = _transform_with_pipeline(X, imputer, scaler, iso)
    proba = model.predict_proba(full)
    return proba.argmax(axis=1).astype(np.int32), proba, full


def tune(data_dir: Path, artifacts_dir: Path, seed: int = 42) -> dict[str, Any]:
    all_ids = set(TRAIN_CHILDREN + TUNE_CHILDREN + VALIDATION_CHILDREN)
    if "child_01" in all_ids:
        raise AssertionError("Reserved child_01 must not enter this tuning run.")
    print("Building training children ...", flush=True)
    train_df = _build_children(data_dir, TRAIN_CHILDREN)
    print("Building tuning children ...", flush=True)
    tune_df = _build_children(data_dir, TUNE_CHILDREN)
    print("Building validation children ...", flush=True)
    val_df = _build_children(data_dir, VALIDATION_CHILDREN)

    train_worn = train_df[train_df["sensor_contact"].astype(bool)].reset_index(drop=True)
    X_train = train_worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y_train = train_worn["target_label"].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    X_fit, y_fit = _subsample_safe_for_training(X_train, y_train, seed=seed)
    imputer, scaler, iso, X_fit_full = _fit_feature_pipeline(X_fit, y_fit, seed=seed)

    tune_worn = tune_df[tune_df["sensor_contact"].astype(bool)].reset_index(drop=True)
    X_tune = tune_worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    X_tune_full = _transform_with_pipeline(X_tune, imputer, scaler, iso)
    # Fit each candidate only on train children; children 08-09 are only used to
    # choose class weights and thresholds, and 10-12 remain untouched until final scoring.
    base_weights = compute_class_weight(class_weight="balanced", classes=np.array([0, 1, 2]), y=y_fit)
    weight_pairs = [(0.5, 0.5), (0.5, 1.0), (1.0, 0.5), (1.0, 1.0), (1.0, 2.0), (2.0, 1.0), (2.0, 2.0)]
    candidates: list[dict[str, Any]] = []
    tune_y = tune_worn["target_label"].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    for warning_factor, emergency_factor in weight_pairs:
        weights = {0: float(base_weights[0]), 1: float(base_weights[1] * warning_factor), 2: float(base_weights[2] * emergency_factor)}
        model = _make_weighted_model(weights, seed)
        model.fit(X_fit_full, y_fit)
        probs = model.predict_proba(X_tune_full)
        thresholds, tuning_metrics = _choose_thresholds(tune_y, probs)
        candidates.append({
            "warning_weight_factor": warning_factor,
            "emergency_weight_factor": emergency_factor,
            "class_weights": {str(k): v for k, v in weights.items()},
            "thresholds": thresholds,
            "tuning_metrics": tuning_metrics,
            "model": model,
        })
        print(f"  tuned weight factors warning={warning_factor:g}, emergency={emergency_factor:g}, thresholds={thresholds}", flush=True)

    chosen = max(candidates, key=lambda c: c["tuning_metrics"]["tuning_risk_macro_f1"])

    # Train a like-for-like baseline with balanced class weights and argmax.
    baseline_model = _make_lgbm(seed=seed)
    baseline_model.fit(X_fit_full, y_fit)
    # Final evaluation set includes worn and unworn windows for the deployed policy;
    # raw model scores are calculated for all, while the policy handles unworn bands.
    val_worn = val_df[val_df["sensor_contact"].astype(bool)].reset_index(drop=True)
    val_raw_baseline, _, _ = _score_group(baseline_model, val_worn, imputer, scaler, iso)
    val_policy_baseline, _, _ = _score_group(baseline_model, val_df, imputer, scaler, iso)
    _, val_probs, _ = _score_group(chosen["model"], val_df, imputer, scaler, iso)
    tuned_thresholds = chosen["thresholds"]
    val_after = _threshold_predict(val_probs, tuned_thresholds["Warning"], tuned_thresholds["Emergency"])
    y_val_worn = val_worn["target_label"].map(CLASS_TO_IDX).to_numpy(dtype=np.int32)
    rules = load_safety_rules()

    # Scores also include per-window raw classifier metrics, so threshold changes
    # can be separated from the deployed persistence/rule policy.
    before_raw_report = _class_report(y_val_worn, val_raw_baseline)
    after_raw_report = _class_report(y_val_worn, val_after[val_df["sensor_contact"].astype(bool).to_numpy()])
    before_system = _system_evaluation(val_df, val_policy_baseline, rules)
    after_system = _system_evaluation(val_df, val_after, rules)

    artifacts_dir.mkdir(parents=True, exist_ok=True)
    bundle = {
        "feature_columns": list(MODEL_FEATURE_COLUMNS),
        "base_feature_columns": list(BASE_FEATURE_COLUMNS),
        "classes": list(CLASSES),
        "imputer": imputer,
        "scaler": scaler,
        "isolation_forest": iso,
        "lightgbm": chosen["model"],
        "primary_model": "lightgbm",
        "window_seconds": 30,
        "step_seconds": 5,
        "trained_children": TRAIN_CHILDREN,
        "training_protocol": "childwise_train_tune_validation",
        "class_thresholds": tuned_thresholds,
        "class_weights": chosen["class_weights"],
    }
    joblib.dump(bundle, artifacts_dir / "safenest_childwise_tuned_bundle.joblib")
    report: dict[str, Any] = {
        "data_split": {
            "training_children": TRAIN_CHILDREN,
            "tuning_children": TUNE_CHILDREN,
            "validation_children": VALIDATION_CHILDREN,
            "reserved_test_child_excluded": "child_01",
            "child_intersection_checks": {
                "train_tune": sorted(set(TRAIN_CHILDREN) & set(TUNE_CHILDREN)),
                "train_validation": sorted(set(TRAIN_CHILDREN) & set(VALIDATION_CHILDREN)),
                "tune_validation": sorted(set(TUNE_CHILDREN) & set(VALIDATION_CHILDREN)),
            },
            "test_csv_read": False,
        },
        "counts": {
            "train_windows": int(len(train_df)), "tuning_windows": int(len(tune_df)), "validation_windows": int(len(val_df)),
            "validation_class_support": {c: int((val_df["target_label"] == c).sum()) for c in CLASSES},
        },
        "tuning": {
            "objective": "maximize mean Warning/Emergency F1 subject to Warning recall >= 0.70 and Emergency recall >= 0.95 on children 08-09",
            "candidate_weight_factors": [[w, e] for w, e in weight_pairs],
            "selected_warning_weight_factor": chosen["warning_weight_factor"],
            "selected_emergency_weight_factor": chosen["emergency_weight_factor"],
            "selected_class_weights": chosen["class_weights"],
            "selected_thresholds": tuned_thresholds,
            "selected_tuning_metrics": chosen["tuning_metrics"],
        },
        "validation_before": {"raw_model": before_raw_report, "system_after_3_window_and_safety_rules": before_system},
        "validation_after": {"raw_model": after_raw_report, "system_after_3_window_and_safety_rules": after_system},
        "false_positive_scenario_analysis": {
            "before": {"by_activity": before_system["false_positive_alerts_by_activity"], "by_source": before_system["false_positive_alerts_by_source"]},
            "after": {"by_activity": after_system["false_positive_alerts_by_activity"], "by_source": after_system["false_positive_alerts_by_source"]},
        },
    }
    (artifacts_dir / "childwise_tuning_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    (artifacts_dir / "childwise_tuning_report.md").write_text(render_summary(report), encoding="utf-8")
    return report


def render_summary(report: dict[str, Any]) -> str:
    split = report["data_split"]
    lines = [
        "# Child-wise model tuning and validation", "",
        "## Split and leakage audit", "",
        f"- Train children: {', '.join(split['training_children'])}",
        f"- Weight/threshold tuning children: {', '.join(split['tuning_children'])}",
        f"- Final validation children: {', '.join(split['validation_children'])}",
        f"- Reserved test child excluded from this run: {split['reserved_test_child_excluded']}",
        f"- Test CSV read: {split['test_csv_read']}",
        f"- Child intersections: `{json.dumps(split['child_intersection_checks'])}`", "",
        "## Validation before and after", "",
        "Raw confusion matrices (rows=true; columns=predicted; Safe, Warning, Emergency):", "",
        f"- Before: `{report['validation_before']['raw_model']['confusion_matrix']['matrix']}`",
        f"- After: `{report['validation_after']['raw_model']['confusion_matrix']['matrix']}`", "",
        "System confusion matrices after safety rules and the three-window policy (same row/column order):", "",
        f"- Before: `{report['validation_before']['system_after_3_window_and_safety_rules']['confusion_matrix']['matrix']}`",
        f"- After: `{report['validation_after']['system_after_3_window_and_safety_rules']['confusion_matrix']['matrix']}`", "",
        "Raw per-class validation results:", "",
        "| Class | Precision before | Precision after | Recall before | Recall after | F1 before | F1 after |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    before_classes = report["validation_before"]["raw_model"]["classification_report"]
    after_classes = report["validation_after"]["raw_model"]["classification_report"]
    for cls in CLASSES:
        before_row, after_row = before_classes[cls], after_classes[cls]
        lines.append(
            f"| {cls} | {before_row['precision']:.3f} | {after_row['precision']:.3f} | "
            f"{before_row['recall']:.3f} | {after_row['recall']:.3f} | "
            f"{before_row['f1-score']:.3f} | {after_row['f1-score']:.3f} |"
        )
    lines += [
        "", "| System metric | Before | After |", "| --- | ---: | ---: |",
    ]
    b, a = report["validation_before"]["system_after_3_window_and_safety_rules"], report["validation_after"]["system_after_3_window_and_safety_rules"]
    for key, label in [("missed_emergencies", "Missed Emergency events"), ("false_alerts_per_hour", "False alerts per hour"), ("emergency_events", "Emergency events"), ("detected_emergencies", "Detected Emergency events")]:
        lines.append(f"| {label} | {b[key]} | {a[key]} |")
    for title, result in (("Before", b), ("After", a)):
        delay = result["detection_delay_seconds"]
        lines += ["", f"### {title} detection delay", "", f"Detected emergency events: {delay['detected_events']}; mean={delay['mean']}; median={delay['median']}; p95={delay['p95']} seconds."]
        lines += ["", f"### {title} false alerts by scenario", "", f"- Activity: `{json.dumps(result['false_positive_alerts_by_activity'])}`", f"- Source: `{json.dumps(result['false_positive_alerts_by_source'])}`"]
    weights = report["tuning"]["selected_class_weights"]
    thresholds = report["tuning"]["selected_thresholds"]
    lines += [
        "", "## Weights and thresholds selected on children 08-09", "",
        f"- Selected class weights: Safe={weights['0']:.4f}, Warning={weights['1']:.4f}, Emergency={weights['2']:.4f}",
        f"- Weight multipliers vs balanced baseline: Warning={report['tuning']['selected_warning_weight_factor']}, Emergency={report['tuning']['selected_emergency_weight_factor']}",
        f"- Probability thresholds: Warning={thresholds['Warning']:.2f}, Emergency={thresholds['Emergency']:.2f}",
        f"- Tuning constraint: {report['tuning']['objective']}",
        "", "Detailed class metrics and event-level values are in `childwise_tuning_report.json`.", "",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, default=Path("data/synthetic"))
    parser.add_argument("--artifacts-dir", type=Path, default=Path("artifacts"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    result = tune(args.data_dir, args.artifacts_dir, args.seed)
    print(json.dumps({
        "split": result["data_split"],
        "thresholds": result["tuning"]["selected_thresholds"],
        "before": result["validation_before"]["system_after_3_window_and_safety_rules"],
        "after": result["validation_after"]["system_after_3_window_and_safety_rules"],
    }, indent=2))


if __name__ == "__main__":
    main()
