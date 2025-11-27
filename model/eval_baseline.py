import os, json, joblib
from sklearn.metrics import classification_report

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")
MODELS_DIR = os.path.join(BASE, "models")

def load_jsonl(p): return [json.loads(l) for l in open(p, "r", encoding="utf-8")]

def eval_lang(lang):
    model_path = os.path.join(MODELS_DIR, lang, "clf.pkl")
    if not os.path.exists(model_path):
        print(f"[WARN] missing {model_path}"); return
    clf = joblib.load(model_path)
    test = [r for r in load_jsonl(os.path.join(DATASETS,"test.jsonl")) if r.get("lang")==lang]
    X = [r["code"] for r in test]; y = [r["label"] for r in test]
    yp = clf.predict(X)
    print(f"\n=== {lang.upper()} TEST REPORT ===")
    print(classification_report(y, yp, digits=3))

if __name__ == "__main__":
    for lang in ["python","javascript"]:
        eval_lang(lang)
