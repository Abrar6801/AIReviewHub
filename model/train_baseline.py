import os, json, argparse, joblib
from typing import List, Dict
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import Pipeline, FeatureUnion
from sklearn.linear_model import LogisticRegression
from sklearn.calibration import CalibratedClassifierCV
from sklearn.metrics import classification_report

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

def load_jsonl(p): return [json.loads(l) for l in open(p, "r", encoding="utf-8")]
def by_lang(rows, lang): return [r for r in rows if r.get("lang")==lang]
def xy(rows): return [r["code"] for r in rows], [r["label"] for r in rows]

def train_one(lang, train_rows, val_rows, c=1.0):
    print(f"[INFO] {lang}: train={len(train_rows)} val={len(val_rows)}")

    feats = FeatureUnion(transformer_list=[
        ("char", TfidfVectorizer(analyzer="char_wb", ngram_range=(3,5), min_df=2, max_features=300_000)),
        ("word", TfidfVectorizer(analyzer="word", ngram_range=(1,2), min_df=2, max_features=200_000,
                                 token_pattern=r"(?u)\b\w+\b"))
    ])

    base = Pipeline([
        ("feats", feats),
        ("clf", LogisticRegression(
            C=c, max_iter=2000, class_weight="balanced", n_jobs=-1,
            solver="saga", penalty="l2"))
    ])

    # Calibrate for better confidence scores
    clf = CalibratedClassifierCV(base, method="sigmoid", cv=3)

    Xtr, ytr = xy(train_rows); clf.fit(Xtr, ytr)
    Xv, yv = xy(val_rows); yp = clf.predict(Xv)
    print(f"\n=== {lang.upper()} VAL REPORT ===")
    print(classification_report(yv, yp, digits=3))

    out = os.path.join(MODELS_DIR, lang); os.makedirs(out, exist_ok=True)
    joblib.dump(clf, os.path.join(out, "clf.pkl"))

def main():
    parser = argparse.ArgumentParser(); parser.add_argument("--c", type=float, default=1.0)
    args = parser.parse_args()
    train = load_jsonl(os.path.join(DATASETS, "train.jsonl"))
    val   = load_jsonl(os.path.join(DATASETS, "val.jsonl"))
    for lang in ["python","javascript"]:
        tr = by_lang(train, lang); va = by_lang(val, lang)
        if tr and va: train_one(lang, tr, va, c=args.c)
        else: print(f"[WARN] missing data for {lang}")

if __name__ == "__main__":
    main()
