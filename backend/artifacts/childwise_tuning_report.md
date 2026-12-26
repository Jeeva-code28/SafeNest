# Child-wise model tuning and validation

## Split and leakage audit

- Train children: child_02, child_03, child_04, child_05, child_06, child_07
- Weight/threshold tuning children: child_08, child_09
- Final validation children: child_10, child_11, child_12
- Reserved test child excluded from this run: child_01
- Test CSV read: False
- Child intersections: `{"train_tune": [], "train_validation": [], "tune_validation": []}`

## Validation before and after

Raw confusion matrices (rows=true; columns=predicted; Safe, Warning, Emergency):

- Before: `[[358400, 387, 63], [66, 1861, 17], [2, 0, 697]]`
- After: `[[358714, 101, 35], [113, 1831, 0], [6, 0, 693]]`

System confusion matrices after safety rules and the three-window policy (same row/column order):

- Before: `[[358002, 785, 63], [64, 3235, 17], [2, 0, 697]]`
- After: `[[358314, 500, 36], [70, 3246, 0], [6, 0, 693]]`

Raw per-class validation results:

| Class | Precision before | Precision after | Recall before | Recall after | F1 before | F1 after |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Safe | 1.000 | 1.000 | 0.999 | 1.000 | 0.999 | 1.000 |
| Warning | 0.828 | 0.948 | 0.957 | 0.942 | 0.888 | 0.945 |
| Emergency | 0.897 | 0.952 | 0.997 | 0.991 | 0.944 | 0.971 |

| System metric | Before | After |
| --- | ---: | ---: |
| Missed Emergency events | 0 | 0 |
| False alerts per hour | 0.3234260675457815 | 0.3075523955189947 |
| Emergency events | 21 | 21 |
| Detected Emergency events | 21 | 21 |

### Before detection delay

Detected emergency events: 21; mean=1.6666666666666667; median=0.0; p95=10.0 seconds.

### Before false alerts by scenario

- Activity: `{"studying": 13, "running": 8, "walking": 3, "sleeping": 137, "playing": 1, "resting": 1}`
- Source: `{"safety:spo2_warning_low": 12, "model:Emergency": 8, "safety:spo2_emergency_low": 2, "model:Warning": 4, "safety:hr_warning_low": 137}`

### After detection delay

Detected emergency events: 21; mean=1.6666666666666667; median=0.0; p95=10.0 seconds.

### After false alerts by scenario

- Activity: `{"studying": 11, "running": 2, "walking": 2, "sleeping": 138, "playing": 1, "resting": 1}`
- Source: `{"safety:spo2_warning_low": 12, "model:Emergency": 2, "safety:spo2_emergency_low": 2, "safety:hr_warning_low": 137, "model:Warning": 2}`

## Weights and thresholds selected on children 08-09

- Selected class weights: Safe=0.3750, Warning=8.2045, Emergency=22.3305
- Weight multipliers vs balanced baseline: Warning=2.0, Emergency=2.0
- Probability thresholds: Warning=0.95, Emergency=0.95
- Tuning constraint: maximize mean Warning/Emergency F1 subject to Warning recall >= 0.70 and Emergency recall >= 0.95 on children 08-09

Detailed class metrics and event-level values are in `childwise_tuning_report.json`.
