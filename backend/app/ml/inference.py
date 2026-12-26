from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from app.core.config import get_settings, load_safety_rules
from app.ml.explainer import shap_to_plain_sentence
from app.ml.features import BASE_FEATURE_COLUMNS, MODEL_FEATURE_COLUMNS
from app.services.safety_rules import evaluate_safety_rules

logger = logging.getLogger(__name__)


@dataclass
class WindowAssessment:
    status: str  # Strictly "Safe" | "Warning" | "Emergency"
    reason: str
    triggered_by: str  # "model" | "safety_rule" | "band_not_worn"
    triggered_rule: str | None
    should_alert: bool
    anomaly_score: float | None
    probabilities: dict[str, float]
    top_shap_features: list[dict[str, Any]]
    suppress_vitals: bool


class SafeNestPredictor:
    """Loads the trained SafeNest bundle and runs inference + SHAP + safety rules."""

    def __init__(self, bundle_path: Path | None = None) -> None:
        self.rules = load_safety_rules()
        self.bundle_path = bundle_path or (get_settings().artifacts_path / "safenest_bundle.joblib")
        self.bundle: dict[str, Any] | None = None
        self._shap_explainer: Any = None
        self.reload()

    def reload(self) -> bool:
        if not self.bundle_path.exists():
            logger.warning("Model bundle not found at %s; running in safety-rules-only mode.", self.bundle_path)
            self.bundle = None
            self._shap_explainer = None
            return False
        self.bundle = joblib.load(self.bundle_path)
        self._shap_explainer = None
        try:
            import shap

            self._shap_explainer = shap.TreeExplainer(self.bundle["lightgbm"])
        except Exception as exc:  # pragma: no cover - graceful fallback
            logger.warning("SHAP TreeExplainer initialization failed: %s", exc)
        return True

    @property
    def is_loaded(self) -> bool:
        return self.bundle is not None

    def _compute_top_shap(self, X_full: np.ndarray, class_idx: int) -> list[dict[str, Any]]:
        if self._shap_explainer is None or self.bundle is None:
            return []
        try:
            sv = self._shap_explainer.shap_values(X_full)
            if isinstance(sv, list):
                cls_vals = np.asarray(sv[class_idx][0], dtype=np.float64)
            else:
                arr = np.asarray(sv, dtype=np.float64)
                if arr.ndim == 3:
                    cls_vals = arr[0, :, class_idx]
                else:
                    cls_vals = arr[0]
            pairs = []
            for idx, fname in enumerate(MODEL_FEATURE_COLUMNS):
                contrib = float(cls_vals[idx])
                if contrib > 0:
                    pairs.append(
                        {
                            "feature": fname,
                            "value": round(float(X_full[0, idx]), 3),
                            "contribution": round(contrib, 4),
                        }
                    )
            pairs.sort(key=lambda d: d["contribution"], reverse=True)
            return pairs[:3]
        except Exception as exc:  # pragma: no cover
            logger.warning("SHAP computation error: %s", exc)
            return []

    def assess_window(
        self,
        window_features: dict[str, Any],
        age: float | int,
        consecutive_risky_before: int,
    ) -> WindowAssessment:
        sensor_contact = bool(window_features.get("sensor_contact", True))
        rule_res = evaluate_safety_rules(window_features, age=age, rules=self.rules)

        # Case 1: Emergency safety rule always overrides model immediately
        if rule_res.triggered and rule_res.severity == "Emergency":
            return WindowAssessment(
                status="Emergency",
                reason=str(rule_res.reason),
                triggered_by="safety_rule",
                triggered_rule=rule_res.rule_name,
                should_alert=True,
                anomaly_score=None,
                probabilities={},
                top_shap_features=[],
                suppress_vitals=not sensor_contact,
            )

        # Case 2: Band not worn (never Safe; Warning with alert_id null unless geofence Emergency above)
        if not sensor_contact:
            return WindowAssessment(
                status="Warning",
                reason=self.rules["band_not_worn"]["reason"],
                triggered_by="band_not_worn",
                triggered_rule="band_not_worn",
                should_alert=False,
                anomaly_score=None,
                probabilities={},
                top_shap_features=[],
                suppress_vitals=True,
            )

        # Case 3: Band worn -> run IsolationForest + LightGBM + SHAP
        # (A Warning safety rule alerts immediately, but never downgrades a model Emergency.)
        if self.bundle is None:
            if rule_res.triggered:
                return WindowAssessment(
                    status=str(rule_res.severity),
                    reason=str(rule_res.reason),
                    triggered_by="safety_rule",
                    triggered_rule=rule_res.rule_name,
                    should_alert=True,
                    anomaly_score=None,
                    probabilities={},
                    top_shap_features=[],
                    suppress_vitals=False,
                )
            return WindowAssessment(
                status="Safe",
                reason="All vitals and location look normal for this activity.",
                triggered_by="model",
                triggered_rule=None,
                should_alert=False,
                anomaly_score=None,
                probabilities={"Safe": 1.0, "Warning": 0.0, "Emergency": 0.0},
                top_shap_features=[],
                suppress_vitals=False,
            )

        X_base = np.array(
            [[np.nan if window_features.get(c) is None else float(window_features[c]) for c in BASE_FEATURE_COLUMNS]],
            dtype=np.float32,
        )
        X_imp = self.bundle["imputer"].transform(X_base)
        X_scaled = self.bundle["scaler"].transform(X_imp)
        anom_score = float(-self.bundle["isolation_forest"].decision_function(X_scaled)[0])
        X_full = np.column_stack([X_imp, [anom_score]])

        clf = self.bundle["lightgbm"]
        probs = clf.predict_proba(X_full)[0]
        classes: list[str] = self.bundle["classes"]
        thresholds = self.bundle.get("class_thresholds")
        if thresholds:
            # Child-wise tuned bundle: evaluate explicit class thresholds with
            # Emergency priority, then Warning, otherwise Safe.
            pred_status = "Safe"
            if float(probs[classes.index("Warning")]) >= float(thresholds["Warning"]):
                pred_status = "Warning"
            if float(probs[classes.index("Emergency")]) >= float(thresholds["Emergency"]):
                pred_status = "Emergency"
            pred_idx = classes.index(pred_status)
        else:
            pred_idx = int(np.argmax(probs))
            pred_status = classes[pred_idx]
        prob_dict = {cls: round(float(probs[i]), 4) for i, cls in enumerate(classes)}

        # If model predicts Emergency, let it stand (never downgrade to Warning rule)
        if rule_res.triggered and pred_status != "Emergency":
            return WindowAssessment(
                status=str(rule_res.severity),
                reason=str(rule_res.reason),
                triggered_by="safety_rule",
                triggered_rule=rule_res.rule_name,
                should_alert=True,
                anomaly_score=round(anom_score, 4),
                probabilities=prob_dict,
                top_shap_features=[],
                suppress_vitals=False,
            )

        top_shap = self._compute_top_shap(X_full, pred_idx) if pred_status != "Safe" else []
        reason = shap_to_plain_sentence(pred_status, top_shap)

        n_needed = int(self.rules["alert_policy"]["consecutive_risky_windows_for_alert"])
        should_alert = pred_status in {"Warning", "Emergency"} and (consecutive_risky_before + 1) >= n_needed

        return WindowAssessment(
            status=pred_status,
            reason=reason,
            triggered_by="model",
            triggered_rule=None,
            should_alert=should_alert,
            anomaly_score=round(anom_score, 4),
            probabilities=prob_dict,
            top_shap_features=top_shap,
            suppress_vitals=False,
        )
