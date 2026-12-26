# SafeNest Single-Child Training

- Raw rows: 362,880
- Labeled windows: 72,571
- Holdout: latest 20% of windows (14,515)

## Chronological holdout classification report

```json
{
  "Safe": {
    "precision": 0.9963122738658503,
    "recall": 0.9988838507150332,
    "f1-score": 0.9975964050579997,
    "support": 14335.0
  },
  "Warning": {
    "precision": 0.782608695652174,
    "recall": 0.4444444444444444,
    "f1-score": 0.5669291338582677,
    "support": 81.0
  },
  "Emergency": {
    "precision": 0.0,
    "recall": 0.0,
    "f1-score": 0.0,
    "support": 25.0
  },
  "accuracy": 0.9940447337442005,
  "macro avg": {
    "precision": 0.5929736565060081,
    "recall": 0.48110943171982584,
    "f1-score": 0.5215085129720891,
    "support": 14441.0
  },
  "weighted avg": {
    "precision": 0.9933888061917312,
    "recall": 0.9940447337442005,
    "f1-score": 0.9934537584896438,
    "support": 14441.0
  }
}
```
