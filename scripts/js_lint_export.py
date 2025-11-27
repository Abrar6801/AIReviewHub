import os, glob, json, subprocess, tempfile, shutil
from shutil import which
from tqdm import tqdm

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))

# Prefer js_code; fall back to javascript_code
SRC = os.path.join(BASE, "data", "js_code")
if not os.path.isdir(SRC):
    SRC = os.path.join(BASE, "data", "javascript_code")

OUT = os.path.join(BASE, "datasets", "tmp_js_findings.jsonl")

CHUNK = 200  # tune 100–400 based on your RAM

def find_eslint_cmd():
    """
    Return (cmd_list, use_shell) for Windows-friendly ESLint invocation.
    Priority:
      1) local node_modules/.bin/eslint.cmd
      2) global eslint on PATH
      3) npx eslint (requires shell=True)
    """
    local_cmd = os.path.join(BASE, "node_modules", ".bin", "eslint.cmd")
    if os.path.isfile(local_cmd):
        return ([local_cmd], False)

    global_cmd = which("eslint")
    if global_cmd:
        return ([global_cmd], False)

    npx_cmd = which("npx")
    if npx_cmd:
        # With npx we must use shell=True on Windows to resolve the shim
        return (["npx", "eslint"], True)

    return (None, False)

def run_eslint_on_batch(tmp_js_paths, eslint_cmd, use_shell):
    """
    Run ESLint on a batch of files.
    Returns the parsed JSON report list (or []).
    """
    if eslint_cmd is None:
        raise RuntimeError("ESLint not found. Install locally: npm i -D eslint@9 eslint-config-standard eslint-plugin-import eslint-plugin-n")

    if use_shell:
        # Build a shell command string when using npx (Windows)
        # Quote each path to be safe
        quoted = " ".join([f'"{p}"' for p in tmp_js_paths])
        cmd_str = " ".join(eslint_cmd + ["-f", "json", quoted])
        res = subprocess.run(cmd_str, capture_output=True, text=True, check=False, shell=True)
    else:
        cmd = eslint_cmd + ["-f", "json"] + tmp_js_paths
        res = subprocess.run(cmd, capture_output=True, text=True, check=False, shell=False)

    if not res.stdout.strip():
        return []
    try:
        return json.loads(res.stdout)
    except Exception:
        return []

def main():
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    files = glob.glob(os.path.join(SRC, "*.txt"))
    print(f"[INFO] js_lint_export using SRC={SRC}, files={len(files)}")

    eslint_cmd, use_shell = find_eslint_cmd()
    print(f"[INFO] ESLint resolver → cmd={eslint_cmd}  shell={use_shell}")

    with tempfile.TemporaryDirectory() as tmp, open(OUT, "w", encoding="utf-8") as out:
        for i in tqdm(range(0, len(files), CHUNK), desc="ESLint (js, chunks)"):
            batch = files[i:i+CHUNK]
            tmp_js_paths = []

            # Copy .txt → .js so ESLint treats it as JavaScript
            for fp in batch:
                tmp_js = os.path.join(tmp, os.path.basename(fp).replace(".txt", ".js"))
                shutil.copyfile(fp, tmp_js)
                tmp_js_paths.append(tmp_js)

            reports = run_eslint_on_batch(tmp_js_paths, eslint_cmd, use_shell)
            if not reports:
                continue

            for rep in reports:
                file_txt = os.path.basename(rep.get("filePath", "")).replace(".js", ".txt")
                for m in rep.get("messages", []):
                    rec = {
                        "lang": "javascript",
                        "file": file_txt,
                        "category": "style",
                        "severity": "LOW" if m.get("severity", 1) == 1 else "MED",
                        "rule_id": m.get("ruleId"),
                        "line_start": m.get("line"),
                        "line_end": m.get("endLine") or m.get("line"),
                        "explanation": m.get("message")
                    }
                    out.write(json.dumps(rec) + "\n")

    print(f"Saved lint findings → {OUT}")

if __name__ == "__main__":
    main()
