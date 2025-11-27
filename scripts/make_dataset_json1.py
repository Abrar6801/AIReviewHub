# scripts/make_dataset_json1.py
# Build train/val/test JSONL from:
#  - Clean pools:   data/python_code_valid/*.txt, data/js_code/*.txt (or data/javascript_code/*.txt)
#  - Style labels:  datasets/tmp_py_findings.jsonl, datasets/tmp_js_findings.jsonl
#  - Buggy pools:   data/python_code_buggy/*.txt, data/js_code_buggy/*.txt  (optional)
#
# Outputs:
#  - datasets/train.jsonl
#  - datasets/val.jsonl
#  - datasets/test.jsonl

import os
import glob
import json
import random
from tqdm import tqdm

# ---------------------------
# Config
# ---------------------------
random.seed(13)

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATA = os.path.join(BASE, "data")
DATASETS = os.path.join(BASE, "datasets")

# Splits: 80/10/10
TRAIN_RATIO, VAL_RATIO = 0.8, 0.1

# Optional cap to keep dataset smaller in dev; set to None to disable
# You can override via environment variable MAX_SAMPLES
MAX_SAMPLES = os.getenv("MAX_SAMPLES")
MAX_SAMPLES = int(MAX_SAMPLES) if (MAX_SAMPLES and MAX_SAMPLES.isdigit()) else None


# ---------------------------
# Helpers
# ---------------------------
def is_useful(code: str) -> bool:
    """Simple heuristic to drop ultra-short or trivial snippets."""
    lines = [ln for ln in code.splitlines() if ln.strip()]
    return len(lines) >= 5 and len(code) >= 120  # tune thresholds as needed


def read_files(folder):
    """Read all .txt files in folder into [{'file', 'code'}]."""
    if not os.path.isdir(folder):
        return []
    files = glob.glob(os.path.join(folder, "*.txt"))
    items = []
    for fp in tqdm(files, desc=f"read_files({os.path.basename(folder)})"):
        try:
            with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                code = f.read()
        except Exception:
            # Skip unreadable files
            continue

        if not is_useful(code):
            continue

        items.append({"file": os.path.basename(fp), "code": code})
    return items


def load_jsonl(fp):
    """Load JSONL file into list of dicts (or empty if not found)."""
    items = []
    if not os.path.exists(fp):
        return items
    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                items.append(json.loads(line))
            except Exception:
                # Skip malformed lines
                continue
    return items


def dump_jsonl(path, arr):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in arr:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


# ---------------------------
# Main builder
# ---------------------------
def main():
    os.makedirs(DATASETS, exist_ok=True)

    # Source folders
    py_clean_dir = os.path.join(DATA, "python_code_valid")
    js_clean_dir = os.path.join(DATA, "js_code")
    if not os.path.isdir(js_clean_dir):
        # fallback if Phase 1 saved "javascript_code"
        alt = os.path.join(DATA, "javascript_code")
        if os.path.isdir(alt):
            js_clean_dir = alt

    py_bug_dir = os.path.join(DATA, "python_code_buggy")
    js_bug_dir = os.path.join(DATA, "js_code_buggy")

    # Load pools
    py_clean = read_files(py_clean_dir)
    js_clean = read_files(js_clean_dir)
    py_bug = read_files(py_bug_dir)
    js_bug = read_files(js_bug_dir)

    # Load style findings (from linters)
    py_style_fp = os.path.join(DATASETS, "tmp_py_findings.jsonl")
    js_style_fp = os.path.join(DATASETS, "tmp_js_findings.jsonl")
    py_style = load_jsonl(py_style_fp)
    js_style = load_jsonl(js_style_fp)

    # Debug pool sizes
    print(
        "[DEBUG] pools:",
        f"py_clean={len(py_clean)}",
        f"js_clean={len(js_clean)}",
        f"py_bug={len(py_bug)}",
        f"js_bug={len(js_bug)}",
        f"py_style={len(py_style)}",
        f"js_style={len(js_style)}",
    )

    # Build a map: (lang, file) -> list of style findings
    style_by_file = {}
    for rec in py_style + js_style:
        lang = rec.get("lang")
        fname = rec.get("file")
        if not lang or not fname:
            continue
        style_by_file.setdefault((lang, fname), []).append(rec)

    samples = []

    def trailer_from_findings(findings):
        # Turn rule IDs & short texts into a compact, learnable tail
        if not findings:
            return ""
        toks = []
        for f in findings[:5]:
            rid = (f.get("rule_id") or "RULE").upper().replace("-", "_")
            toks.append(f" RULE_{rid} ")
        return "\n\n/* FEATURES */ " + " ".join(toks) + " /* END */"

    # Attach style/clean labels for python/js clean pools
    def add_style_samples(clean_items, lang):
        for item in clean_items:
            key = (lang, item["file"])
            findings = style_by_file.get(key, [])
            if findings:
                code_with_trailer = item["code"] + trailer_from_findings(findings)
                samples.append(
                    {
                        "lang": lang,
                        "label": "style",
                        "category": "style",
                        "severity": "LOW",
                        "explanations": [f.get("explanation", "") for f in findings][:5],
                        "code": code_with_trailer,
                    }
                )
            else:
                samples.append(
                    {
                        "lang": lang,
                        "label": "clean",
                        "category": "clean",
                        "severity": "LOW",
                        "explanations": [],
                        "code": item["code"],
                    }
                )

    add_style_samples(py_clean, "python")
    add_style_samples(js_clean, "javascript")

    # Add bug samples from synthetic pools (if any)
    for item in py_bug:
        samples.append(
            {
                "lang": "python",
                "label": "bug",
                "category": "bug",
                "severity": "MED",
                "explanations": [
                    "Potential logic boundary issue (off-by-one or comparison tweak)."
                ],
                "code": item["code"],
            }
        )
    for item in js_bug:
        samples.append(
            {
                "lang": "javascript",
                "label": "bug",
                "category": "bug",
                "severity": "MED",
                "explanations": [
                    "Potential logic/robustness issue (loose equality or negated condition)."
                ],
                "code": item["code"],
            }
        )

    # Optional cap to keep dataset manageable
    random.shuffle(samples)

    # Balance across (lang, label) buckets so we do not drown bugs
    buckets = {}
    for s in samples:
        key = (s["lang"], s["label"])
        buckets.setdefault(key, []).append(s)

    if not buckets:
        print("[WARN] No samples built; did you run the Phase 1–2 scripts?")
        return

    for key in buckets:
        random.shuffle(buckets[key])

    # Target size per bucket
    min_bucket = min(len(v) for v in buckets.values())
    if MAX_SAMPLES is not None:
        per_bucket_cap = max(1, MAX_SAMPLES // max(1, len(buckets)))
        per_bucket = min(min_bucket, per_bucket_cap)
    else:
        per_bucket = min_bucket

    balanced = []
    for key, rows in buckets.items():
        balanced.extend(rows[:per_bucket])

    random.shuffle(balanced)
    n = len(balanced)
    n_train = int(n * TRAIN_RATIO)
    n_val = int(n * VAL_RATIO)
    n_test = n - n_train - n_val

    train = balanced[:n_train]
    val = balanced[n_train : n_train + n_val]
    test = balanced[n_train + n_val :]

    dump_jsonl(os.path.join(DATASETS, "train.jsonl"), train)
    dump_jsonl(os.path.join(DATASETS, "val.jsonl"), val)
    dump_jsonl(os.path.join(DATASETS, "test.jsonl"), test)

    print(
        f"[OK] Wrote train={len(train)} val={len(val)} test={len(test)} to {DATASETS}"
    )


if __name__ == "__main__":
    main()
