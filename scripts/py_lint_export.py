import os, glob, json, subprocess, tempfile, shutil
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
SRC = os.path.join(BASE, "data", "python_code_valid")
OUT = os.path.join(BASE, "datasets", "tmp_py_findings.jsonl")

def run_flake8_on_textfile(txt_path, tmp_dir):
    # Copy .txt → .py so flake8 treats it as Python
    tmp_py = os.path.join(tmp_dir, os.path.basename(txt_path).replace(".txt", ".py"))
    shutil.copyfile(txt_path, tmp_py)
    cmd = [
        "flake8",
        "--jobs=auto",
        "--format=%(path)s::%(row)d::%(col)d::%(code)s::%(text)s",
        tmp_py,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, check=False)
    return res.stdout.strip().splitlines() if res.stdout.strip() else []

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    print(f"[INFO] py_lint_export using SRC={SRC}, files={len(files)}")
    with tempfile.TemporaryDirectory() as tmp, open(OUT, "w", encoding="utf-8") as out:
        for fp in tqdm(files, desc="Flake8 (python)"):
            try:
                issues = run_flake8_on_textfile(fp, tmp)
            except Exception:
                issues = []
            for line in issues:
                path, row, col, code, text = line.split("::", 4)
                out.write(json.dumps({
                    "lang": "python",
                    "file": os.path.basename(fp),
                    "category": "style",
                    "severity": "LOW",
                    "rule_id": code,
                    "line_start": int(row),
                    "line_end": int(row),
                    "explanation": text
                }) + "\n")
    print(f"Saved lint findings → {OUT}")

if __name__ == "__main__":
    main()
