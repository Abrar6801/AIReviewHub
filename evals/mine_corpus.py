"""Mine real Python and JavaScript functions from permissively-licensed GitHub
repositories, for use as an evaluation corpus.

Deliberately NOT a training-set builder. The output is raw, unlabelled code
with provenance attached; labelling is a separate, reviewable step.

Why not CodeSearchNet: the training splits already come from it, so reusing it
would let a model be evaluated on the distribution it was fitted to.

Usage:
    GITHUB_TOKEN=... python evals/mine_corpus.py --per-lang 120
"""
import argparse
import ast
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request

API = "https://api.github.com"

# Permissively licensed, widely used, and not part of CodeSearchNet's crawl.
REPOS = {
    "python": [
        ("psf", "requests", "MIT"),
        ("pallets", "click", "BSD-3-Clause"),
        ("encode", "httpx", "BSD-3-Clause"),
        ("psf", "black", "MIT"),
        ("tiangolo", "typer", "MIT"),
    ],
    "javascript": [
        ("lodash", "lodash", "MIT"),
        ("axios", "axios", "MIT"),
        ("expressjs", "express", "MIT"),
        ("chalk", "chalk", "MIT"),
        ("sindresorhus", "got", "MIT"),
    ],
}

EXT = {"python": ".py", "javascript": ".js"}
MIN_LINES, MAX_LINES = 5, 40


def _get(url: str, token: str, raw: bool = False):
    req = urllib.request.Request(url)
    req.add_header("Accept", "application/vnd.github.raw" if raw else "application/vnd.github+json")
    req.add_header("User-Agent", "aireviewhub-eval-miner")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read()
                return body if raw else json.loads(body)
        except urllib.error.HTTPError as exc:
            if exc.code == 403 and attempt < 3:
                wait = 2 ** (attempt + 3)
                print(f"  rate limited, sleeping {wait}s", file=sys.stderr)
                time.sleep(wait)
                continue
            raise
        except urllib.error.URLError:
            if attempt < 3:
                time.sleep(2 ** attempt)
                continue
            raise
    return None


def extract_python(source: str):
    """Yield (name, code) for each top-level-ish function of a workable size."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return
    lines = source.splitlines()
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        start = node.lineno - 1
        end = getattr(node, "end_lineno", node.lineno)
        if not (MIN_LINES <= end - start <= MAX_LINES):
            continue
        block = "\n".join(lines[start:end])
        # Strip common indentation so the snippet parses standalone.
        pad = len(block) - len(block.lstrip(" "))
        if pad:
            block = "\n".join(ln[pad:] if len(ln) >= pad else ln for ln in block.splitlines())
        yield node.name, block


# function foo() {...}  |  const foo = function () {...}  |  const foo = (a) => {...}
_JS_FN = re.compile(
    r"^(?:export\s+)?(?:async\s+)?function\s+(\w+)\s*\([^)]*\)\s*\{"
    r"|^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?function\s*\**\s*\([^)]*\)\s*\{"
    r"|^(?:export\s+)?(?:const|let|var)\s+(\w+)\s*=\s*(?:async\s+)?\([^)]*\)\s*=>\s*\{",
    re.MULTILINE,
)


def extract_javascript(source: str):
    """Brace-match JS function declarations. Crude but adequate for a corpus."""
    for m in _JS_FN.finditer(source):
        name = m.group(1) or m.group(2) or m.group(3)
        i = source.index("{", m.start())
        depth, j = 0, i
        while j < len(source):
            if source[j] == "{":
                depth += 1
            elif source[j] == "}":
                depth -= 1
                if depth == 0:
                    break
            j += 1
        block = source[m.start(): j + 1]
        n = block.count("\n") + 1
        if MIN_LINES <= n <= MAX_LINES:
            yield name, block


def list_files(owner, repo, lang, token, limit=40):
    """Walk the default branch tree for files with the right extension."""
    meta = _get(f"{API}/repos/{owner}/{repo}", token)
    branch = meta["default_branch"]
    tree = _get(f"{API}/repos/{owner}/{repo}/git/trees/{branch}?recursive=1", token)
    out = []
    for node in tree.get("tree", []):
        path = node.get("path", "")
        if node.get("type") != "blob" or not path.endswith(EXT[lang]):
            continue
        if any(seg in path for seg in ("test", "spec", "vendor", "dist", "min.", "fixtures")):
            continue
        out.append((path, node["sha"]))
        if len(out) >= limit:
            break
    return branch, out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--per-lang", type=int, default=120)
    ap.add_argument("--per-repo", type=int, default=0,
                    help="0 = per_lang split evenly across the repos for that language")
    ap.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "corpus.jsonl"))
    args = ap.parse_args()

    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        print("[WARN] No GITHUB_TOKEN; unauthenticated API allows only 60 requests/hour",
              file=sys.stderr)

    rows, seen = [], set()
    for lang, repos in REPOS.items():
        collected = 0
        # Spread the quota across repos; a single large repo otherwise supplies
        # the entire language and the corpus inherits one project's style.
        per_repo = args.per_repo or max(1, args.per_lang // len(repos))
        for owner, repo, license_id in repos:
            if collected >= args.per_lang:
                break
            from_this_repo = 0
            print(f"[{lang}] {owner}/{repo}", file=sys.stderr)
            try:
                branch, files = list_files(owner, repo, lang, token)
            except Exception as exc:
                print(f"  skipped: {exc}", file=sys.stderr)
                continue

            for path, _sha in files:
                if collected >= args.per_lang or from_this_repo >= per_repo:
                    break
                try:
                    raw = _get(f"{API}/repos/{owner}/{repo}/contents/{path}?ref={branch}",
                               token, raw=True)
                except Exception:
                    continue
                source = raw.decode("utf-8", errors="replace")
                extractor = extract_python if lang == "python" else extract_javascript
                for name, code in extractor(source):
                    key = re.sub(r"\s+", " ", code).strip()
                    if key in seen:
                        continue
                    seen.add(key)
                    rows.append({
                        "id": f"{lang}-{len(rows):04d}",
                        "lang": lang,
                        "code": code,
                        "source": {
                            "repo": f"{owner}/{repo}",
                            "path": path,
                            "ref": branch,
                            "symbol": name,
                            "license": license_id,
                        },
                    })
                    collected += 1
                    from_this_repo += 1
                    if collected >= args.per_lang or from_this_repo >= per_repo:
                        break

    with open(args.out, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"[OK] wrote {len(rows)} snippets to {args.out}", file=sys.stderr)


if __name__ == "__main__":
    main()
