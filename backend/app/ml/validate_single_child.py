"""Evaluate a trained SafeNest bundle on a separate labeled single-child CSV."""
from __future__ import annotations

import argparse
import html
import json
import tempfile
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.metrics import classification_report, confusion_matrix

from app.ml.features import BASE_FEATURE_COLUMNS, stream_windows_from_csv
from app.ml.train_evaluate import CLASSES, _transform_with_pipeline


def build_windows(path: Path) -> tuple[pd.DataFrame, int]:
    raw = pd.read_csv(path)
    required = {"timestamp", "child_id", "label", "sensor_contact"}
    missing = sorted(required - set(raw.columns))
    if missing:
        raise ValueError(f"CSV is missing required columns: {missing}")
    raw["timestamp"] = pd.to_datetime(raw["timestamp"], utc=True, errors="coerce")
    raw = raw.dropna(subset=["timestamp"]).sort_values("timestamp", kind="stable")
    with tempfile.TemporaryDirectory(prefix="safenest_validate_") as td:
        sorted_csv = Path(td) / "child_01.csv"
        raw.to_csv(sorted_csv, index=False)
        windows = stream_windows_from_csv(
            csv_path=str(sorted_csv), window_seconds=30, step_seconds=5,
            chunk_size=86_400, update_baseline_from_labels=False,
        )
    windows = windows[windows["target_label"].isin(CLASSES)].sort_values("window_start").reset_index(drop=True)
    return windows, len(raw)


def evaluate(validation_csv: Path, bundle_path: Path) -> dict:
    bundle = joblib.load(bundle_path)
    windows, raw_rows = build_windows(validation_csv)
    worn = windows[windows["sensor_contact"].astype(bool)]
    X = worn[list(BASE_FEATURE_COLUMNS)].to_numpy(dtype=np.float32)
    y = worn["target_label"].to_numpy()
    X_full = _transform_with_pipeline(X, bundle["imputer"], bundle["scaler"], bundle["isolation_forest"])
    pred = np.asarray(bundle["classes"])[bundle["lightgbm"].predict(X_full)]
    return {
        "evaluation_protocol": "separate_validation_dataset",
        "raw_rows": int(raw_rows),
        "total_windows": int(len(windows)),
        "worn_windows": int(len(worn)),
        "class_counts_all_windows": {c: int((windows["target_label"] == c).sum()) for c in CLASSES},
        "class_counts_worn_windows": {c: int((worn["target_label"] == c).sum()) for c in CLASSES},
        "predicted_class_counts": {c: int((pred == c).sum()) for c in CLASSES},
        "classification_report": classification_report(y, pred, labels=list(CLASSES), output_dict=True, zero_division=0),
        "confusion_matrix": {"labels": list(CLASSES), "matrix": confusion_matrix(y, pred, labels=list(CLASSES)).tolist()},
    }


def write_metric_images(report: dict, output_dir: Path, split_name: str) -> list[Path]:
    """Write dependency-free SVG charts so reports work without matplotlib."""
    output_dir.mkdir(parents=True, exist_ok=True)
    created: list[Path] = []
    metrics_path = output_dir / f"{split_name}_class_metrics.svg"
    colors = {"Precision": "#2563eb", "Recall": "#16a34a", "F1": "#ea580c"}
    bar_w, gap, left, top = 180, 22, 170, 105
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="500" viewBox="0 0 960 500">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="480" y="42" text-anchor="middle" font-family="Arial" font-size="24" font-weight="700">{html.escape(split_name.title())} Set: Precision, Recall and F1</text>',
    ]
    for i, (name, color) in enumerate(colors.items()):
        x = 230 + i * 180
        svg.append(f'<rect x="{x}" y="65" width="18" height="18" fill="{color}"/><text x="{x+25}" y="80" font-family="Arial" font-size="15">{name}</text>')
    for tick in range(0, 11, 2):
        y = top + 300 - tick * 30
        svg.append(f'<line x1="{left}" y1="{y}" x2="900" y2="{y}" stroke="#e5e7eb"/><text x="145" y="{y+5}" text-anchor="end" font-family="Arial" font-size="13" fill="#475569">{tick*10}%</text>')
    for ci, cls in enumerate(CLASSES):
        base_x = 260 + ci * 220
        row = report["classification_report"][cls]
        for mi, key in enumerate(("precision", "recall", "f1-score")):
            value = float(row[key])
            height = value * 300
            x = base_x + mi * 55
            y = top + 300 - height
            color = list(colors.values())[mi]
            svg.append(f'<rect x="{x}" y="{y:.1f}" width="38" height="{height:.1f}" rx="3" fill="{color}"/>')
            svg.append(f'<text x="{x+19}" y="{y-7:.1f}" text-anchor="middle" font-family="Arial" font-size="12">{value:.2f}</text>')
        support = int(row["support"])
        svg.append(f'<text x="{base_x+65}" y="445" text-anchor="middle" font-family="Arial" font-size="16" font-weight="700">{html.escape(cls)}</text>')
        svg.append(f'<text x="{base_x+65}" y="466" text-anchor="middle" font-family="Arial" font-size="12" fill="#475569">n={support:,}</text>')
    svg.append('</svg>')
    metrics_path.write_text("\n".join(svg), encoding="utf-8")
    created.append(metrics_path)

    cm_path = output_dir / f"{split_name}_confusion_matrix.svg"
    matrix = report["confusion_matrix"]["matrix"]
    peak = max(1, max(max(row) for row in matrix))
    cell, x0, y0 = 175, 220, 135
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="850" height="570" viewBox="0 0 850 570">',
        '<rect width="100%" height="100%" fill="#ffffff"/>',
        f'<text x="425" y="42" text-anchor="middle" font-family="Arial" font-size="24" font-weight="700">{html.escape(split_name.title())} Set: Confusion Matrix</text>',
        '<text x="510" y="90" text-anchor="middle" font-family="Arial" font-size="15">Predicted label</text>',
        '<text x="42" y="310" text-anchor="middle" transform="rotate(-90 42 310)" font-family="Arial" font-size="15">True label</text>',
    ]
    for j, cls in enumerate(CLASSES):
        svg.append(f'<text x="{x0+j*cell+cell/2}" y="120" text-anchor="middle" font-family="Arial" font-size="15" font-weight="700">{html.escape(cls)}</text>')
    for i, cls in enumerate(CLASSES):
        svg.append(f'<text x="{x0-18}" y="{y0+i*cell+cell/2+5}" text-anchor="end" font-family="Arial" font-size="15" font-weight="700">{html.escape(cls)}</text>')
        for j, _ in enumerate(CLASSES):
            value = int(matrix[i][j])
            intensity = value / peak
            shade = int(245 - 120 * intensity)
            fill = f"#{shade:02x}{min(255, shade+5):02x}{max(0, shade-25):02x}"
            text_color = "#ffffff" if intensity > 0.55 else "#0f172a"
            x, y = x0 + j * cell, y0 + i * cell
            svg.append(f'<rect x="{x}" y="{y}" width="{cell-4}" height="{cell-4}" fill="{fill}" stroke="#ffffff" stroke-width="3"/>')
            svg.append(f'<text x="{x+(cell-4)/2}" y="{y+(cell-4)/2+7}" text-anchor="middle" font-family="Arial" font-size="22" font-weight="700" fill="{text_color}">{value:,}</text>')
    svg.append('<text x="220" y="525" font-family="Arial" font-size="12" fill="#475569">Rows are true labels; columns are predicted labels.</text>')
    svg.append('</svg>')
    cm_path.write_text("\n".join(svg), encoding="utf-8")
    created.append(cm_path)
    return created


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, default=Path("artifacts/safenest_bundle.joblib"))
    parser.add_argument("--output", type=Path, default=Path("artifacts/validation_report.json"))
    parser.add_argument("--split-name", default="validation")
    args = parser.parse_args()
    report = evaluate(args.input, args.bundle)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    cls_report = report["classification_report"]
    cm = report["confusion_matrix"]["matrix"]
    summary = [
        f"# SafeNest {args.split_name.title()} Results", "",
        f"- Raw rows: {report['raw_rows']:,}",
        f"- Labeled windows: {report['total_windows']:,}",
        f"- Worn windows scored: {report['worn_windows']:,}",
        "- Accuracy: {:.2%}".format(cls_report["accuracy"]),
        "- Macro F1: {:.3f}".format(cls_report["macro avg"]["f1-score"]),
        "", "| Class | Support | Precision | Recall | F1 |", "| --- | ---: | ---: | ---: | ---: |",
    ]
    for cls in CLASSES:
        row = cls_report[cls]
        summary.append(f"| {cls} | {int(row['support']):,} | {row['precision']:.3f} | {row['recall']:.3f} | {row['f1-score']:.3f} |")
    summary += [
        "", "Confusion matrix (rows=true, columns=predicted; Safe, Warning, Emergency):", "",
        "```text", *["  " + str(row) for row in cm], "```", "",
        f"The {args.split_name} set contains one child and is strongly class imbalanced. This report is a holdout check, not proof of generalization to other children. The model weights were not changed during scoring.", "",
    ]
    summary_path = args.output.with_name(f"{args.split_name}_summary.md")
    summary_path.write_text("\n".join(summary), encoding="utf-8")
    images = write_metric_images(report, args.output.parent, args.split_name)
    print("Charts:", ", ".join(str(path) for path in images))
    print(json.dumps({"windows": report["total_windows"], "class_counts": report["class_counts_worn_windows"], "report": report["classification_report"]}, indent=2))


if __name__ == "__main__":
    main()
