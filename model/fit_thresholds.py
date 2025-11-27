import os
import json
import joblib
import numpy as np

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")


def load_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, "r", encoding="utf-8") as f:
        return [json.loads(l) for l in f if l.strip()]


def fit_thresholds_for_lang(lang: str):
    model_path = os.path.join(MODELS_DIR, lang, "clf.pkl")
    if not os.path.exists(model_path):
        print(f"[WARN] Skipping {lang}: missing model at {model_path}")
        return

    clf = joblib.load(model_path)
    val_rows = [r for r in load_jsonl(os.path.join(DATASETS, "val.jsonl")) if r.get("lang") == lang]
    if not val_rows:
        print(f"[WARN] Skipping {lang}: no validation rows")
        return

    X = [r["code"] for r in val_rows]
    y_true = np.array([r["label"] for r in val_rows])

    proba = clf.predict_proba(X)
    classes = np.array(list(clf.classes_))

    thresholds = {}
    cand = np.linspace(0.3, 0.9, 13)  # 0.30, 0.35, ..., 0.90

    for idx, c in enumerate(classes):
        y_is_c = (y_true == c).astype(int)
        scores = proba[:, idx]

        best_thr = 0.5
        best_f1 = -1.0
        for thr in cand:
            y_pred_c = (scores >= thr).astype(int)
            tp = int(((y_pred_c == 1) & (y_is_c == 1)).sum())
            fp = int(((y_pred_c == 1) & (y_is_c == 0)).sum())
            fn = int(((y_pred_c == 0) & (y_is_c == 1)).sum())
            if tp == 0 and fp == 0 and fn == 0:
                continue
            prec = tp / (tp + fp) if tp + fp > 0 else 0.0
            rec = tp / (tp + fn) if tp + fn > 0 else 0.0
            if prec + rec == 0:
                f1 = 0.0
            else:
                f1 = 2 * prec * rec / (prec + rec)
            if f1 > best_f1:
                best_f1 = f1
                best_thr = float(thr)

        thresholds[str(c)] = best_thr
        print(f"[{lang}] class={c} -> thr={best_thr:.3f} (F1={best_f1:.3f})")

    out_dir = os.path.join(MODELS_DIR, lang)
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "thresholds.json")
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump({"thresholds": thresholds}, f, indent=2)
    print(f"[OK] Saved thresholds for {lang} to {out_path}")


def main():
    for lang in ("python", "javascript"):
        fit_thresholds_for_lang(lang)


if __name__ == "__main__":
    main()

