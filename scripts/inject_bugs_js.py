import os, glob, random, re
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "javascript_code")
DST = os.path.join(BASE, "data", "js_code_buggy")
random.seed(42)

def loose_equality(code):
    return re.sub(r"===\s*", "== ", code, count=1)

def negated_condition(code):
    return re.sub(r"\bif\s*\(\s*([^!][^)]*)\)", r"if (!(\1))", code, count=1)

TRANSFORMS = [loose_equality, negated_condition]

def main():
    os.makedirs(DST, exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    used = 0
    target = max(1000, int(len(files) * 0.4))  # 40% of js files (adjust 0.25–0.5)
    for fp in tqdm(random.sample(files, min(target, len(files))), desc="Inject JS bugs"):
        code = open(fp, "r", encoding="utf-8", errors="ignore").read()
        new_code = random.choice(TRANSFORMS)(code)
        new_code = new_code + "\n// BUG_FEATURE LOOSE_EQ_OR_NEGATED_COND\n"
        out = os.path.join(DST, os.path.basename(fp).replace(".txt", "_buggy.txt"))
        with open(out, "w", encoding="utf-8") as f:
            f.write(new_code)
        used += 1
    print(f"Created {used} buggy js files → {DST}")

if __name__ == "__main__":
    main()
