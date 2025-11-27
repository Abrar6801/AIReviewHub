"""
Small helper to download JavaScript snippets from the
`code_search_net` dataset into `data/javascript_code/`.

This overlaps with the top-level `download_hf_dataset.py` script but
can be convenient when you only want JS.
"""

import os
from datasets import load_dataset
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
OUT_DIR = os.path.join(BASE, "data", "javascript_code")


def main(count: int = 5000):
    os.makedirs(OUT_DIR, exist_ok=True)
    ds = load_dataset("code_search_net", "javascript", trust_remote_code=True)
    idx = 0
    for item in tqdm(ds["train"], desc="JS from code_search_net"):
        code = item.get("func_code_string") or item.get("code")
        if not code:
            continue
        idx += 1
        fp = os.path.join(OUT_DIR, f"javascript_{idx:05d}.txt")
        with open(fp, "w", encoding="utf-8") as f:
            f.write(code)
        if idx >= count:
            break
    print(f"[OK] Saved {idx} JS snippets to {OUT_DIR}")


if __name__ == "__main__":
    main()

