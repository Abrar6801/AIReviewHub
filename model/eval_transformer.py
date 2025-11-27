"""
Evaluate transformer classifiers (Phase 5/6) on the JSONL test split.

Usage:
  python -m model.eval_transformer --lang python
  python -m model.eval_transformer --lang javascript
"""

import os
import argparse
import json

import numpy as np
from sklearn.metrics import classification_report, precision_recall_fscore_support

try:  # soft dependency
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
except Exception:  # pragma: no cover
    torch = None  # type: ignore
    AutoTokenizer = AutoModelForSequenceClassification = None  # type: ignore

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

LABELS = ["clean", "style", "bug"]


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def eval_lang(lang: str):
    if torch is None:
        raise SystemExit("transformers / torch not available in this environment.")

    model_dir = os.path.join(MODELS_DIR, lang, "hf-cls")
    if not os.path.isdir(model_dir):
        raise SystemExit(f"Missing transformer classifier for {lang} at {model_dir}")

    tok = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir)
    model.eval()

    rows = [r for r in load_jsonl(os.path.join(DATASETS, "test.jsonl")) if r.get("lang") == lang]
    if not rows:
        raise SystemExit(f"No test rows for lang={lang}")

    texts = [r["code"] for r in rows]
    y_true = [r["label"] for r in rows]

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)

    y_pred = []
    batch_size = 8
    for i in range(0, len(texts), batch_size):
        batch = texts[i : i + batch_size]
        inputs = tok(
            batch,
            return_tensors="pt",
            truncation=True,
            max_length=256,
            padding=True,
        ).to(device)
        with torch.no_grad():
            logits = model(**inputs).logits
            probs = torch.softmax(logits, dim=-1)
            idx = probs.argmax(dim=-1).cpu().numpy()
        for j in idx:
            if hasattr(model.config, "id2label"):
                y_pred.append(str(model.config.id2label[int(j)]))
            else:
                y_pred.append(LABELS[int(j)])

    print(f"\n=== {lang.upper()} TRANSFORMER TEST REPORT ===")
    print(classification_report(y_true, y_pred, digits=3))

    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=LABELS, average="macro"
    )
    return {
        "precision_macro": float(prec),
        "recall_macro": float(rec),
        "f1_macro": float(f1),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "javascript"], required=True)
    args = ap.parse_args()
    metrics = eval_lang(args.lang)
    print("\nSummary:", metrics)


if __name__ == "__main__":
    main()

