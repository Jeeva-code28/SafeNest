# SafeNest Separate Validation Results

- Raw rows: 120,960
- Labeled windows: 24,187
- Worn windows scored: 24,099
- Accuracy: 98.41%
- Macro F1: 0.743

| Class | Support | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: |
| Safe | 23,851 | 0.999 | 0.985 | 0.992 |
| Warning | 174 | 0.323 | 0.862 | 0.470 |
| Emergency | 74 | 0.622 | 1.000 | 0.767 |

Confusion matrix (rows=true, columns=predicted; Safe, Warning, Emergency):

```text
  [23492, 314, 45]
  [24, 150, 0]
  [0, 0, 74]
```

The separate set contains one child and is strongly class imbalanced. This report is a holdout check, not proof of generalization to other children. The model was trained on the training CSV only.

The validation results show high Emergency recall and lower Warning precision. Keep the current model parameters for now; changing the fit based on this validation set would make it part of model tuning and remove its value as an independent check. Improve Warning precision using a separate tuning split, then rerun this validation on a fresh holdout.
