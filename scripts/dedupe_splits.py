"""Remove cross-split duplicates and redundant columns from the dataset splits.

Two problems in the committed splits:

1. Fourteen code samples appear byte-identical in both train and test. Any
   metric computed over them is partly memorisation, not generalisation.

2. `category` is a verbatim copy of `label` in all 16,528 rows, and `severity`
   is a pure function of the label (every bug is MED, every clean is LOW). They
   carry no information, and `severity` in particular would leak the target
   straight into the features if it were ever used as one.

Duplicates are removed from the split with the weaker claim: test and val are
kept intact so held-out metrics stay comparable, and the training copy is the
one dropped. Comparison is on whitespace-normalised code, which also catches
reindented near-duplicates.

Usage:
    python scripts/dedupe_splits.py            # report only
    python scripts/dedupe_splits.py --apply    # rewrite the splits
"""
import argparse
import json
import os
import re

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
DATASETS = os.path.join(BASE, "datasets")

REDUNDANT_COLUMNS = ("category", "severity")


def norm(code: str) -> str:
    return re.sub(r"\s+", " ", code).strip()


def load(split):
    path = os.path.join(DATASETS, f"{split}.jsonl")
    if not os.path.exists(path):
        return None, path
    with open(path, encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()], path


def dump(rows, path):
    with open(path, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true", help="rewrite the splits in place")
    args = ap.parse_args()

    splits = {}
    for name in ("train", "val", "test"):
        rows, path = load(name)
        if rows is None:
            print(f"[WARN] missing {path}")
            return
        splits[name] = (rows, path)

    held_out = set()
    for name in ("val", "test"):
        held_out |= {norm(r["code"]) for r in splits[name][0]}

    train_rows, train_path = splits["train"]
    keep = [r for r in train_rows if norm(r["code"]) not in held_out]
    removed = len(train_rows) - len(keep)

    # Within-split duplicates too: they inflate a split's apparent size.
    seen, deduped = set(), []
    for r in keep:
        k = norm(r["code"])
        if k in seen:
            continue
        seen.add(k)
        deduped.append(r)
    internal = len(keep) - len(deduped)

    print(f"train rows                     {len(train_rows)}")
    print(f"  leaked into val/test         {removed}")
    print(f"  duplicated within train      {internal}")
    print(f"  remaining after dedupe       {len(deduped)}")

    present = [c for c in REDUNDANT_COLUMNS if any(c in r for r in train_rows)]
    print(f"redundant columns to drop      {present or 'none'}")

    if not args.apply:
        print("\n(report only — pass --apply to rewrite)")
        return

    for name, (rows, path) in splits.items():
        out = deduped if name == "train" else rows
        out = [{k: v for k, v in r.items() if k not in REDUNDANT_COLUMNS} for r in out]
        dump(out, path)
        print(f"[OK] wrote {path} ({len(out)} rows)")


if __name__ == "__main__":
    main()
