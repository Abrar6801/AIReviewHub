import os, glob, random, re
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "python_code_valid")
DST = os.path.join(BASE, "data", "python_code_buggy")
random.seed(42)

def off_by_one_for_loops(code):
    return re.sub(r"range\(\s*([a-zA-Z_][\w]*)\s*\)", r"range(\1 - 1)", code, count=1)

def wrong_comparison(code):
    code = re.sub(r">=\s*", "> ", code, count=1)
    code = re.sub(r"<=\s*", "< ", code, count=1)
    return code

TRANSFORMS = [off_by_one_for_loops, wrong_comparison]

def main():
    os.makedirs(DST, exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    used = 0
    target = max(1000, int(len(files) * 0.4))  # 40% of valid python files (adjust 0.25–0.5)
    for fp in tqdm(random.sample(files, min(target, len(files))), desc="Inject PY bugs"):
        code = open(fp, "r", encoding="utf-8", errors="ignore").read()
        new_code = random.choice(TRANSFORMS)(code)
        new_code = new_code + "\n# BUG_FEATURE OFF_BY_ONE_OR_COMPARISON\n"
        out = os.path.join(DST, os.path.basename(fp).replace(".txt", "_buggy.txt"))
        with open(out, "w", encoding="utf-8") as f:
            f.write(new_code)
        used += 1
    print(f"Created {used} buggy python files → {DST}")

if __name__ == "__main__":
    main()
