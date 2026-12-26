# SafeNest Test Results

- Raw rows: 120,960
- Labeled windows: 24,187
- Worn windows scored: 24,103
- Accuracy: 98.31%
- Macro F1: 0.733

| Class | Support | Precision | Recall | F1 |
| --- | ---: | ---: | ---: | ---: |
| Safe | 23,853 | 0.999 | 0.984 | 0.991 |
| Warning | 178 | 0.309 | 0.843 | 0.452 |
| Emergency | 72 | 0.612 | 0.986 | 0.755 |

Confusion matrix (rows=true, columns=predicted; Safe, Warning, Emergency):

```text
  [23474, 335, 44]
  [27, 150, 1]
  [1, 0, 71]
```

The test set contains one child and is strongly class imbalanced. This report is a holdout check, not proof of generalization to other children. The model weights were not changed during scoring.
