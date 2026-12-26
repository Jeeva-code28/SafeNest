from __future__ import annotations

from typing import Any

# Friendly parent-facing phrases for each model feature (no ML jargon!)
FEATURE_PHRASES_POSITIVE: dict[str, str] = {
    "hr_mean": "heart rate is elevated",
    "hr_slope": "heart rate is rising quickly",
    "hr_diff_from_baseline": "heart rate is higher than usual for this activity",
    "spo2_min": "blood oxygen dipped lower than normal",
    "temp_diff": "skin temperature is warmer than usual",
    "acc_max": "there was a sudden strong impact",
    "jerk_max": "movement showed a sharp jolt",
    "stillness_after_impact": "there was very little movement after an impact",
    "geofence_distance": "child is outside the safe zone",
    "time_outside": "child has been outside the safe zone for an extended time",
    "speed": "movement speed is unusually fast",
    "activity_code": "activity level does not match current vitals",
    "hour": "this pattern is unusual for this time of day",
    "anomaly_score": "overall readings differ from the usual pattern",
}

FEATURE_PHRASES_NEGATIVE: dict[str, str] = {
    "hr_diff_from_baseline": "heart rate is lower than usual for this activity",
    "hr_mean": "heart rate is unusually low",
    "temp_diff": "skin temperature is cooler than usual",
    "spo2_min": "blood oxygen dipped lower than normal",
}


def shap_to_plain_sentence(
    status: str,
    top_features: list[dict[str, Any]],
) -> str:
    """Convert top SHAP feature contributions into one plain, parent-friendly sentence."""
    if status == "Safe":
        return "All vitals and location look normal for this activity."

    if not top_features:
        if status == "Emergency":
            return "Urgent change detected in safety readings; please check on your child immediately."
        return "Readings look slightly unusual compared to normal; keep an eye on your child."

    phrases: list[str] = []
    for item in top_features:
        fname = str(item.get("feature", ""))
        fval = item.get("value")
        # Pick direction-aware wording for signed features
        if fname in {"hr_diff_from_baseline", "temp_diff"} and fval is not None and float(fval) < 0:
            phrase = FEATURE_PHRASES_NEGATIVE.get(fname, FEATURE_PHRASES_POSITIVE.get(fname, ""))
        else:
            phrase = FEATURE_PHRASES_POSITIVE.get(fname, "")
        if phrase and phrase not in phrases:
            phrases.append(phrase)
        if len(phrases) == 2:
            break

    if not phrases:
        return (
            "Urgent change detected in safety readings; please check on your child immediately."
            if status == "Emergency"
            else "Readings look slightly unusual compared to normal; keep an eye on your child."
        )

    if len(phrases) == 1:
        body = phrases[0][0].upper() + phrases[0][1:]
    else:
        body = (phrases[0][0].upper() + phrases[0][1:]) + " and " + phrases[1]

    if status == "Emergency":
        return f"{body}; please check on your child right away."
    return f"{body}."
