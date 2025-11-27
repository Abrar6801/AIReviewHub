import os, ast, glob
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "python_code")
DST = os.path.join(BASE, "data", "python_code_valid")

def main():
    os.makedirs(DST, exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    kept, dropped = 0, 0
    for fp in tqdm(files, desc="Python syntax check"):
        code = open(fp, "r", encoding="utf-8", errors="ignore").read()
        try:
            ast.parse(code)
            out = os.path.join(DST, os.path.basename(fp))
            with open(out, "w", encoding="utf-8") as f:
                f.write(code)
            kept += 1
        except Exception:
            dropped += 1
    print(f"Kept: {kept}, Dropped: {dropped}")

if __name__ == "__main__":
    main()
