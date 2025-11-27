import json, os
from collections import Counter

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")

def count_labels(path):
    c = Counter()
    if not os.path.exists(path): return c
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            r = json.loads(line)
            c[r["label"]] += 1
    return c

def main():
    for split in ["train", "val", "test"]:
        path = os.path.join(DATASETS, f"{split}.jsonl")
        c = count_labels(path)
        print(f"{split.upper()}: {dict(c)}")

if __name__ == "__main__":
    main()
