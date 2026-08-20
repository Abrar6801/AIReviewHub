"""
Evaluate transformer classifiers on the JSONL test split.

Usage:
  python -m model.eval_transformer --lang python
  python -m model.eval_transformer --lang javascript
"""

import os
import argparse
import json

import numpy as np
from sklearn.metrics import (
    classification_report,
    confusion_matrix,
    precision_recall_fscore_support,
)

try:
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
except Exception:
    torch = None  # type: ignore
    AutoTokenizer = AutoModelForSequenceClassification = None  # type: ignore

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS_DIR = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

# Label order used for display. The set actually scored is narrowed at runtime
# to the labels present in the test split — see _present_labels below.
#
# Scoring against a hardcoded three-class list is why every macro-F1 in this
# repo was depressed: `style` has zero rows in every split, so it contributed a
# guaranteed 0.0 to the average. The JavaScript transformer's reported 0.573
# macro-F1 is 0.860 when computed over the classes that exist.
DEFAULT_LABELS = ["clean", "style", "bug"]
LABELS = list(DEFAULT_LABELS)


def _present_labels(y_true, y_pred):
    """Labels with at least one true or predicted instance, in display order."""
    seen = set(y_true) | set(y_pred)
    ordered = [lbl for lbl in DEFAULT_LABELS if lbl in seen]
    ordered += sorted(seen - set(ordered))
    return ordered or list(DEFAULT_LABELS)


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def eval_lang(lang: str):
    if torch is None:
        raise SystemExit("transformers / torch not available.")

    model_dir = os.path.join(MODELS_DIR, lang, "hf-cls")
    if not os.path.isdir(model_dir):
        raise SystemExit(f"Missing transformer model for {lang} at {model_dir}")

    tok = AutoTokenizer.from_pretrained(model_dir)
    model = AutoModelForSequenceClassification.from_pretrained(model_dir)
    model.eval()

    rows = [r for r in load_jsonl(os.path.join(DATASETS_DIR, "test.jsonl")) if r.get("lang") == lang]
    if not rows:
        raise SystemExit(f"No test rows for lang={lang}")

    texts = [r["code"] for r in rows]
    y_true = [r["label"] for r in rows]

    device = "cuda" if torch.cuda.is_available() else "cpu"
    model.to(device)

    y_pred = []
    y_probs = []
    batch_size = 8
    for i in range(0, len(texts), batch_size):
        batch = texts[i: i + batch_size]
        inputs = tok(batch, return_tensors="pt", truncation=True, max_length=256, padding=True).to(device)
        with torch.no_grad():
            logits = model(**inputs).logits
            probs = torch.softmax(logits, dim=-1).cpu().numpy()
            idx = probs.argmax(axis=-1)
        for j, p in zip(idx, probs):
            label = str(model.config.id2label[int(j)]) if hasattr(model.config, "id2label") else LABELS[int(j)]
            y_pred.append(label)
            y_probs.append(p)

    print(f"\n=== {lang.upper()} TRANSFORMER TEST REPORT ===")
    labels = _present_labels(y_true, y_pred)
    dropped = [lbl for lbl in DEFAULT_LABELS if lbl not in labels]
    if dropped:
        print(f"[NOTE] excluded from scoring (no rows in this split): {dropped}")
    print(classification_report(y_true, y_pred, labels=labels, digits=3, zero_division=0))

    print(f"\n=== {lang.upper()} CONFUSION MATRIX (rows=true, cols=pred) ===")
    cm = confusion_matrix(y_true, y_pred, labels=labels)
    header = f"{'':>10}" + "".join(f"{lbl:>10}" for lbl in labels)
    print(header)
    for i, row in enumerate(cm):
        print(f"{labels[i]:>10}" + "".join(f"{v:>10}" for v in row))

    # Per-language breakdown (if lang column present)
    langs_in_data = sorted(set(r.get("lang", lang) for r in rows))
    if len(langs_in_data) > 1:
        for sub_lang in langs_in_data:
            indices = [i for i, r in enumerate(rows) if r.get("lang") == sub_lang]
            if not indices:
                continue
            sub_true = [y_true[i] for i in indices]
            sub_pred = [y_pred[i] for i in indices]
            f1 = precision_recall_fscore_support(sub_true, sub_pred, average="macro", zero_division=0)[2]
            print(f"  {sub_lang}: macro-F1={f1:.3f} (n={len(indices)})")

    prec, rec, f1, _ = precision_recall_fscore_support(
        y_true, y_pred, labels=labels, average="macro", zero_division=0
    )

    # Error analysis — show 5 most confidently wrong predictions
    print("\n=== TOP CONFIDENT ERRORS ===")
    errors = [
        (i, y_true[i], y_pred[i], float(np.max(y_probs[i])))
        for i in range(len(y_true))
        if y_true[i] != y_pred[i]
    ]
    errors.sort(key=lambda x: -x[3])
    for i, true_l, pred_l, conf in errors[:5]:
        snippet = texts[i][:80].replace("\n", " ")
        print(f"  [{conf:.2f}] true={true_l} pred={pred_l} | {snippet!r}...")

    return {"precision_macro": float(prec), "recall_macro": float(rec), "f1_macro": float(f1)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["python", "javascript"], required=True)
    args = ap.parse_args()
    metrics = eval_lang(args.lang)
    print("\nSummary:", metrics)


if __name__ == "__main__":
    main()
