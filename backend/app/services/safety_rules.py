from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from app.core.config import load_safety_rules, resolve_age_group


@dataclass(frozen=True)
class SafetyRuleResult:
    triggered: bool
    severity: str | None = None   # "Warning" | "Emergency" | None
    rule_name: str | None = None
    reason: str | None = None
    immediate_alert: bool = False


def _is_num(val: Any) -> bool:
    return val is not None and isinstance(val, (int, float)) and math.isfinite(float(val))


def evaluate_location_rules(
    geofence_distance: float | None,
    time_outside: float | None,
    speed: float | None,
    rules: dict[str, Any] | None = None,
) -> SafetyRuleResult:
    """Evaluate location and geofence rules. Always runs even when band is not worn."""
    cfg = (rules or load_safety_rules())["location_rules"]
    dist = float(geofence_distance) if _is_num(geofence_distance) else 0.0
    t_out = float(time_outside) if _is_num(time_outside) else 0.0
    spd = float(speed) if _is_num(speed) else 0.0

    if dist >= float(cfg["geofence_distance_emergency_meters"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="geofence_distance_emergency",
            reason=f"Child is about {int(round(dist))} m outside the safe zone.",
            immediate_alert=True,
        )
    if t_out >= float(cfg["time_outside_emergency_seconds"]):
        mins = max(1, int(round(t_out / 60.0)))
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="time_outside_emergency",
            reason=f"Child has been outside the safe zone for about {mins} minutes.",
            immediate_alert=True,
        )
    if dist >= float(cfg["high_speed_outside_distance_min_meters"]) and spd >= float(cfg["high_speed_outside_emergency_mps"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="high_speed_outside_emergency",
            reason="Child is moving rapidly outside the safe zone.",
            immediate_alert=True,
        )
    if dist >= float(cfg["geofence_distance_warning_meters"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="geofence_distance_warning",
            reason=f"Child wandered about {int(round(dist))} m outside the safe zone.",
            immediate_alert=True,
        )
    if t_out >= float(cfg["time_outside_warning_seconds"]):
        mins = max(1, int(round(t_out / 60.0)))
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="time_outside_warning",
            reason=f"Child has been outside the safe zone for about {mins} minutes.",
            immediate_alert=True,
        )
    return SafetyRuleResult(triggered=False)


def evaluate_safety_rules(
    window_features: dict[str, Any],
    age: float | int,
    rules: dict[str, Any] | None = None,
) -> SafetyRuleResult:
    """Evaluate all safety rules loaded from config/safety_rules.yaml.

    Medical disclaimer: thresholds are placeholders to be set by a medical expert.
    Rules always override the ML model and trigger immediate alerts.
    """
    cfg = rules or load_safety_rules()
    sensor_contact = bool(window_features.get("sensor_contact", True))

    # Location & geofence checks ALWAYS execute (even when band is not worn)
    loc_result = evaluate_location_rules(
        geofence_distance=window_features.get("geofence_distance"),
        time_outside=window_features.get("time_outside"),
        speed=window_features.get("speed"),
        rules=cfg,
    )
    if loc_result.severity == "Emergency":
        return loc_result

    # If band is not worn, skip vital-sign checks; location warning still surfaces
    # without creating a vital-sign alert.
    if not sensor_contact:
        return SafetyRuleResult(
            triggered=False,
            severity=cfg["band_not_worn"]["default_status"],
            rule_name="band_not_worn",
            reason=cfg["band_not_worn"]["reason"],
            immediate_alert=False,
        )

    g = cfg["global_rules"]
    age_group = resolve_age_group(age)
    vl = cfg["vital_limits_by_age_group"][age_group]

    hr_mean = window_features.get("hr_mean")
    spo2_min = window_features.get("spo2_min")
    skin_temp = window_features.get("skin_temp_mean")
    acc_max = window_features.get("acc_max")
    jerk_max = window_features.get("jerk_max")
    stillness = window_features.get("stillness_after_impact")

    # ---- EMERGENCY RULES (checked first) ----
    if _is_num(spo2_min) and float(spo2_min) < float(g["spo2_emergency_below"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="spo2_emergency_low",
            reason=f"Blood oxygen dropped sharply to {float(spo2_min):.0f}%.",
            immediate_alert=True,
        )
    if (
        _is_num(acc_max)
        and _is_num(jerk_max)
        and _is_num(stillness)
        and float(acc_max) >= float(g["impact_acc_emergency_min"])
        and float(jerk_max) >= float(g["impact_jerk_emergency_min"])
        and float(stillness) >= float(g["impact_stillness_emergency_min"])
    ):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="fall_impact_stillness_emergency",
            reason="Hard impact detected followed by little movement; check for a fall immediately.",
            immediate_alert=True,
        )
    if _is_num(hr_mean) and float(hr_mean) >= float(vl["hr_emergency_high"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="hr_emergency_high",
            reason=f"Heart rate is dangerously high ({float(hr_mean):.0f} bpm) for this age group.",
            immediate_alert=True,
        )
    if _is_num(hr_mean) and float(hr_mean) <= float(vl["hr_emergency_low"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="hr_emergency_low",
            reason=f"Heart rate is dangerously low ({float(hr_mean):.0f} bpm) for this age group.",
            immediate_alert=True,
        )
    if _is_num(skin_temp) and float(skin_temp) >= float(g["skin_temp_emergency_high"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="temp_emergency_high",
            reason=f"Skin temperature is very high ({float(skin_temp):.1f} C).",
            immediate_alert=True,
        )
    if _is_num(skin_temp) and float(skin_temp) <= float(g["skin_temp_emergency_low"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Emergency",
            rule_name="temp_emergency_low",
            reason=f"Skin temperature is very low ({float(skin_temp):.1f} C).",
            immediate_alert=True,
        )

    # ---- WARNING RULES ----
    if loc_result.triggered:
        return loc_result
    if _is_num(spo2_min) and float(spo2_min) < float(g["spo2_warning_below"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="spo2_warning_low",
            reason=f"Blood oxygen dipped to {float(spo2_min):.0f}%.",
            immediate_alert=True,
        )
    if (
        _is_num(acc_max)
        and _is_num(jerk_max)
        and _is_num(stillness)
        and float(acc_max) >= float(g["impact_acc_warning_min"])
        and float(jerk_max) >= float(g["impact_jerk_warning_min"])
        and float(stillness) >= float(g["impact_stillness_warning_min"])
    ):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="fall_impact_warning",
            reason="Possible hard bump detected followed by brief stillness.",
            immediate_alert=True,
        )
    if _is_num(hr_mean) and float(hr_mean) >= float(vl["hr_warning_high"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="hr_warning_high",
            reason=f"Heart rate is above the safe range ({float(hr_mean):.0f} bpm) for this age group.",
            immediate_alert=True,
        )
    if _is_num(hr_mean) and float(hr_mean) <= float(vl["hr_warning_low"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="hr_warning_low",
            reason=f"Heart rate is below the safe range ({float(hr_mean):.0f} bpm) for this age group.",
            immediate_alert=True,
        )
    if _is_num(skin_temp) and float(skin_temp) >= float(g["skin_temp_warning_high"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="temp_warning_high",
            reason=f"Skin temperature is elevated ({float(skin_temp):.1f} C).",
            immediate_alert=True,
        )
    if _is_num(skin_temp) and float(skin_temp) <= float(g["skin_temp_warning_low"]):
        return SafetyRuleResult(
            triggered=True,
            severity="Warning",
            rule_name="temp_warning_low",
            reason=f"Skin temperature is lower than expected ({float(skin_temp):.1f} C).",
            immediate_alert=True,
        )

    return SafetyRuleResult(triggered=False)
