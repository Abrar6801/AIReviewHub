import ast
import asyncio
import hashlib
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import uuid
import joblib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from typing import Optional

import numpy as np
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, field_validator

# Must run before the module-level os.environ reads in the config block below.
load_dotenv()

# ---------- logging ----------
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
log = logging.getLogger("aireviewhub")

# ---------- optional transformers ----------
try:
    import torch
    from transformers import (
        AutoTokenizer,
        AutoModelForSequenceClassification,
        AutoModelForSeq2SeqLM,
    )
    _TRANSFORMERS_AVAILABLE = True
except Exception:
    torch = None  # type: ignore
    AutoTokenizer = AutoModelForSequenceClassification = AutoModelForSeq2SeqLM = None  # type: ignore
    _TRANSFORMERS_AVAILABLE = False

# ---------- config ----------
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.environ.get("AIREVIEWHUB_MODELS_DIR") or os.path.join(ROOT, "models")
BACKEND = os.environ.get("AIREVIEWHUB_BACKEND", "static").lower()
_DEVICE = "cuda" if _TRANSFORMERS_AVAILABLE and torch.cuda.is_available() else "cpu"  # type: ignore

MAX_CODE_SIZE = int(os.environ.get("AIREVIEWHUB_MAX_CODE_SIZE", "100000"))
MAX_RPM = int(os.environ.get("AIREVIEWHUB_RATE_LIMIT", "60"))
API_KEY = os.environ.get("AIREVIEWHUB_API_KEY", "")
CACHE_SIZE = int(os.environ.get("AIREVIEWHUB_CACHE_SIZE", "256"))
ANALYSIS_TIMEOUT = int(os.environ.get("AIREVIEWHUB_ANALYSIS_TIMEOUT", "15"))
MAX_FINDINGS = int(os.environ.get("AIREVIEWHUB_MAX_FINDINGS", "10"))

# Only trust X-Forwarded-For when we are actually behind a reverse proxy we
# control. Left on by default anywhere, the header is client-supplied and the
# rate limiter becomes trivially bypassable by spoofing it.
TRUST_PROXY = os.environ.get("AIREVIEWHUB_TRUST_PROXY", "false").lower() in {"1", "true", "yes"}
# Number of trusted proxy hops in front of this service. Proxies append the
# peer they saw, so the real client is the Nth entry from the right.
TRUSTED_PROXY_HOPS = max(1, int(os.environ.get("AIREVIEWHUB_TRUSTED_PROXY_HOPS", "1")))
# How often to sweep idle IPs out of the rate-limit table.
RATE_PRUNE_INTERVAL = int(os.environ.get("AIREVIEWHUB_RATE_PRUNE_INTERVAL", "300"))

GROQ_API_KEY = os.environ.get("GROQ_API_KEY", "")
GROQ_MODEL = os.environ.get("GROQ_MODEL", "llama-3.1-8b-instant")

_CORS_ORIGINS_DEFAULT = "http://127.0.0.1:5173,http://localhost:5173,http://localhost:5174,http://127.0.0.1:5174"
CORS_ORIGINS = [
    o.strip()
    for o in os.environ.get("AIREVIEWHUB_CORS_ORIGINS", _CORS_ORIGINS_DEFAULT).split(",")
    if o.strip()
]

_EXECUTOR = ThreadPoolExecutor(max_workers=int(os.environ.get("AIREVIEWHUB_WORKERS", "4")))
_START_TIME = time.time()

# ---------- rate limiter ----------
# NOTE: this table is process-local. Running more than one uvicorn worker gives
# each worker an independent table, so the effective limit becomes
# MAX_RPM * workers. The Dockerfile therefore starts a single worker. Scaling
# horizontally requires moving this state to Redis or similar.
_rate_windows: dict = defaultdict(list)
_rate_lock = threading.Lock()
_last_prune = time.time()


def _client_ip(request: Request) -> str:
    """Resolve the caller's address, honouring X-Forwarded-For only behind a
    proxy we trust.

    Every request arriving through a reverse proxy carries the proxy's address
    as request.client.host, so without this every caller shares one bucket and
    the limiter either does nothing or locks out everyone at once.

    Proxies append the peer address they observed, so with N trusted hops the
    genuine client is the Nth entry counting from the right. Entries further
    left are supplied by the caller and cannot be trusted.
    """
    if TRUST_PROXY:
        forwarded = request.headers.get("X-Forwarded-For", "")
        if forwarded:
            parts = [h.strip() for h in forwarded.split(",") if h.strip()]
            if parts:
                return parts[-min(TRUSTED_PROXY_HOPS, len(parts))]
    return request.client.host if request.client else "unknown"


def _prune_rate_windows(now: float) -> None:
    """Drop IPs with no recent calls. Caller must hold _rate_lock.

    Without this, _rate_windows keeps one entry per address seen since process
    start and grows without bound.
    """
    global _last_prune
    if now - _last_prune < RATE_PRUNE_INTERVAL:
        return
    cutoff = now - 60.0
    for ip in [ip for ip, calls in _rate_windows.items() if not any(t > cutoff for t in calls)]:
        del _rate_windows[ip]
    _last_prune = now


def _is_rate_limited(client_ip: str) -> bool:
    if MAX_RPM <= 0:
        return False
    now = time.time()
    cutoff = now - 60.0
    with _rate_lock:
        _prune_rate_windows(now)
        calls = [t for t in _rate_windows[client_ip] if t > cutoff]
        if len(calls) >= MAX_RPM:
            _rate_windows[client_ip] = calls
            return True
        calls.append(now)
        _rate_windows[client_ip] = calls
    return False


# ---------- response cache (FIFO) ----------
_cache: dict = {}
_cache_keys: list = []


def _cache_get(key: str):
    return _cache.get(key)


def _cache_set(key: str, value) -> None:
    if key in _cache:
        return
    if len(_cache_keys) >= CACHE_SIZE:
        oldest = _cache_keys.pop(0)
        _cache.pop(oldest, None)
    _cache[key] = value
    _cache_keys.append(key)


# ============================================================
# GROQ CLIENT
# ============================================================

_groq_client = None
_groq_lock = threading.Lock()


def _get_groq_client():
    global _groq_client
    with _groq_lock:
        if _groq_client is None and GROQ_API_KEY:
            try:
                from groq import Groq  # type: ignore
                _groq_client = Groq(api_key=GROQ_API_KEY)
                log.info("Groq client ready (model=%s)", GROQ_MODEL)
            except ImportError:
                log.warning("groq package not installed — pip install groq")
            except Exception as exc:
                log.warning("Groq init failed: %s", exc)
    return _groq_client


def _groq_explain_batch(code: str, lang: str, raw_findings: list) -> list:
    """One Groq API call for all findings. Returns list of explanation strings."""
    client = _get_groq_client()
    if not client or not raw_findings:
        return [_template_explain(rf["category"], lang) for rf in raw_findings]

    issues = "\n".join(
        f"{i + 1}. Line {rf['line']}: {rf['message']}"
        for i, rf in enumerate(raw_findings)
    )
    prompt = (
        f"Language: {lang}\n\nCode:\n```{lang}\n{code[:1000]}\n```\n\n"
        f"Issues detected:\n{issues}\n\n"
        "For each issue number write exactly ONE sentence: what the bug/problem is "
        "and how to fix it. Format strictly as:\n1. <explanation>\n2. <explanation>"
    )
    try:
        resp = _get_groq_client().chat.completions.create(
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are a senior code reviewer. Give concise, specific, "
                        "actionable explanations. One sentence per issue."
                    ),
                },
                {"role": "user", "content": prompt},
            ],
            model=GROQ_MODEL,
            max_tokens=400,
            temperature=0.2,
        )
        content = resp.choices[0].message.content.strip()
        explanations = []
        for i, rf in enumerate(raw_findings):
            m = re.search(rf"^{i + 1}\.\s*(.+)$", content, re.MULTILINE)
            explanations.append(m.group(1).strip() if m else _template_explain(rf["category"], lang))
        return explanations
    except Exception as exc:
        log.warning("Groq batch explain failed: %s", exc)
        return [_template_explain(rf["category"], lang) for rf in raw_findings]


def _template_explain(category: str, lang: str) -> str:
    if category == "bug":
        return (
            "Potential logic or boundary issue - verify ranges, comparisons, and conditionals."
            if lang == "python"
            else "Potential logic or type-safety issue - prefer strict equality and verify condition polarity."
        )
    if category == "style":
        return "Style suggestion: improve naming, remove unused variables, or apply language conventions."
    return "No obvious issues found. Consider adding docstrings and tests."


# ============================================================
# RULE-BASED CLASSIFIER (deterministic, zero deps)
# ============================================================

def explain_baseline(label: str, lang: str, code: str, msgs=None) -> str:
    return _template_explain(label, lang)


def _find_line(code: str, pattern: re.Pattern) -> tuple:
    for i, line in enumerate(code.splitlines(), 1):
        if pattern.search(line):
            return i, i
    return 1, max(1, code.count("\n") + 1)


def rule_classify(code: str, lang: str) -> tuple:
    """
    Deterministic rule-based classifier.
    Returns (label, reason, line_start, line_end) or (None, None, 1, total_lines).
    """
    total = max(1, code.count("\n") + 1)

    if lang == "python":
        p = re.compile(r"range\(\s*len\([^)]*\)\s*-\s*1\s*\)")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Off-by-one: `range(len(x) - 1)` skips the last element; use `range(len(x))`.", ls, le

        p = re.compile(r"range\(1,\s*len\([^)]*\)\s*\+\s*1\)")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Off-by-one: loop upper bound goes one past length.", ls, le

        p = re.compile(r"len\([^)]*\)\s*/(?!/)\s*\w+")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Uses `/` with length; consider integer division `//` to avoid float index.", ls, le

        p = re.compile(r"def\s+\w+\s*\([^)]*=\s*(\[\]|\{\}|\(\))")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Mutable default argument; shared across calls — use `None` as default instead.", ls, le

        p = re.compile(r"except\s*(?:\w+\s*)?\:\s*\n\s*pass")
        if p.search(code):
            ls, le = _find_line(code, re.compile(r"except"))
            return "bug", "Silent `except: pass` swallows all exceptions; at minimum log the error.", ls, le

        p = re.compile(r"\bfor\s+\w+\s+in\s+range\(len\([^)]*\)\).*?if\s+\w+\s*>=\s*len", re.S)
        if p.search(code):
            return "bug", "Boundary check happens after iterating full range; potential off-by-one.", 1, total

        p = re.compile(r"\bif\s+\w+\s*>\s*len\(")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Comparison `> len(x)` is exclusive of the boundary; likely should be `>= len(x)`.", ls, le

        try:
            tree = ast.parse(code)
            assigned: set = set()
            load_nodes: list = []

            class _V(ast.NodeVisitor):
                def visit_Name(self, node: ast.Name):
                    if isinstance(node.ctx, ast.Store):
                        assigned.add(node.id)
                    elif isinstance(node.ctx, ast.Load):
                        load_nodes.append(node)
                    self.generic_visit(node)

                def visit_arguments(self, node: ast.arguments):
                    for arg in node.args + node.kwonlyargs:
                        assigned.add(arg.arg)
                    if node.vararg:
                        assigned.add(node.vararg.arg)
                    if node.kwarg:
                        assigned.add(node.kwarg.arg)
                    self.generic_visit(node)

            _V().visit(tree)
            _BUILTINS = {
                "len", "range", "print", "sum", "max", "min", "int", "float", "str",
                "list", "dict", "set", "tuple", "bool", "type", "isinstance", "hasattr",
                "getattr", "setattr", "enumerate", "zip", "map", "filter", "sorted",
                "reversed", "open", "input", "repr", "id", "hash", "abs", "round",
                "None", "True", "False", "Exception", "ValueError", "TypeError",
                "KeyError", "IndexError", "AttributeError", "NotImplementedError",
                "StopIteration", "self", "cls", "super", "object", "property",
                "staticmethod", "classmethod", "__name__", "__file__", "__doc__",
            }
            for node in load_nodes:
                if node.id not in assigned and node.id not in _BUILTINS:
                    ln = getattr(node, "lineno", 1)
                    return "bug", f"Variable `{node.id}` may be used before assignment.", ln, ln
        except SyntaxError:
            pass
        except Exception:
            pass

        p = re.compile(r"return\s+None")
        if p.search(code) and re.search(r"found\s*=", code):
            ls, le = _find_line(code, p)
            return "bug", "Value is found but the function always returns None; missing `return found`.", ls, le

    elif lang == "javascript":
        p = re.compile(r"\bfor\s*\([^)]*<=\s*[^)]*\.length")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Loop uses `<= .length`; use `< .length` to avoid off-by-one.", ls, le

        p = re.compile(r'typeof\s+\w+\s*===?\s*["\']object["\']')
        if p.search(code):
            ls, le = _find_line(code, p)
            return "style", '`typeof x === "object"` is true for `null`; add `x !== null` guard.', ls, le

        p = re.compile(r"(?<![=!<>])==(?!=)")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Loose equality `==` detected; use strict `===` to avoid type coercion bugs.", ls, le

        p = re.compile(r"\bif\s*\(\s*[\w.]+\s*=(?![=!])\s*\w")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Assignment inside `if` condition; use `===` for comparison.", ls, le

        p = re.compile(r"\bvar\s+\w+")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "style", "Use `let` or `const` instead of `var` to avoid function-scoped hoisting issues.", ls, le

        p = re.compile(r"(?:0\.\d+\s*[+\-*]\s*0\.\d+\s*===?\s*0\.\d+|\b\d+\.\d+\s*===?\s*\d+\.\d+)")
        if p.search(code):
            ls, le = _find_line(code, p)
            return "bug", "Floating point equality comparison is unreliable; use `Math.abs(a - b) < epsilon`.", ls, le

    return None, None, 1, total


# ============================================================
# STATIC ANALYSIS — PYTHON
# ============================================================

# pylint messages to suppress for code snippets (can't resolve imports, etc.)
_PYLINT_DISABLE = ",".join([
    "C", "R",           # convention + refactor — too noisy for snippets
    "W0611",            # unused-import (pyflakes handles this)
    "W0612",            # unused-variable (pyflakes handles this)
    "W0621",            # redefined-outer-name (false positives in snippets)
    "W0105",            # pointless-string-statement
    "W0401",            # wildcard-import
    "W0614",            # unused-wildcard-import
    "W0603",            # global-statement
    "W1514",            # unspecified-encoding
    "E0401",            # import-error (can't resolve in snippets)
    "E0611",            # no-name-in-module
])


def run_pylint(code: str) -> list:
    """Run pylint on Python code snippet. Returns list of raw finding dicts."""
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".py", delete=False, encoding="utf-8", prefix="airv_"
        ) as f:
            f.write(code)
            tmp_path = f.name

        result = subprocess.run(
            [
                sys.executable, "-m", "pylint",
                "--output-format=json",
                "--score=no",
                f"--disable={_PYLINT_DISABLE}",
                tmp_path,
            ],
            capture_output=True,
            text=True,
            timeout=ANALYSIS_TIMEOUT,
            encoding="utf-8",
        )

        raw = result.stdout.strip()
        if not raw:
            return []

        try:
            messages = json.loads(raw)
        except json.JSONDecodeError:
            return []

        findings = []
        for msg in messages:
            msg_type = msg.get("type", "convention")
            if msg_type in ("error", "fatal"):
                category, severity = "bug", "HIGH"
            elif msg_type == "warning":
                category, severity = "bug", "MED"
            else:
                category, severity = "style", "LOW"

            findings.append({
                "line": msg.get("line", 1),
                "end_line": msg.get("endLine") or msg.get("line", 1),
                "message": f"{msg.get('symbol', '')}: {msg.get('message', '')}".strip(": "),
                "category": category,
                "severity": severity,
                "tool": "pylint",
                "confidence": 0.90,
            })
        return findings

    except subprocess.TimeoutExpired:
        log.warning("pylint timed out after %ds", ANALYSIS_TIMEOUT)
        return []
    except Exception as exc:
        log.warning("pylint error: %s", exc)
        return []
    finally:
        if tmp_path:
            try:
                os.unlink(tmp_path)
            except OSError:
                pass


def run_pyflakes(code: str) -> list:
    """Run pyflakes on Python code snippet using its internal API."""
    try:
        import pyflakes.checker  # type: ignore
    except ImportError:
        log.warning("pyflakes not installed")
        return []

    findings = []
    try:
        try:
            tree = compile(code, "<snippet>", "exec", ast.PyCF_ONLY_AST)
        except SyntaxError as exc:
            return [{
                "line": exc.lineno or 1,
                "end_line": exc.lineno or 1,
                "message": f"SyntaxError: {exc.msg}",
                "category": "bug",
                "severity": "HIGH",
                "tool": "pyflakes",
                "confidence": 0.98,
            }]

        checker = pyflakes.checker.Checker(tree, "<snippet>")
        for msg in checker.messages:
            cls_name = type(msg).__name__
            if cls_name in (
                "UndefinedName", "UndefinedExport", "UndefinedLocal",
                "DuplicateArgument", "ImportShadowedByLoopVar",
            ):
                category, severity = "bug", "HIGH"
            else:
                # UnusedImport, UnusedVariable, RedefinedWhileUnused, etc.
                category, severity = "style", "LOW"

            findings.append({
                "line": msg.lineno,
                "end_line": msg.lineno,
                "message": str(msg).split(":")[-1].strip(),
                "category": category,
                "severity": severity,
                "tool": "pyflakes",
                "confidence": 0.92,
            })
    except Exception as exc:
        log.warning("pyflakes error: %s", exc)

    return findings


# ============================================================
# STATIC ANALYSIS — JAVASCRIPT (ESLint)
# ============================================================

_ESLINT_CMD: Optional[str] = None
_ESLINT_RESOLVED = False
_ESLINT_LOCK = threading.Lock()

_ESLINT_RULES = {
    "no-undef": "error",
    "no-unused-vars": "off",
    "eqeqeq": ["error", "always", {"null": "ignore"}],
    "no-constant-condition": "error",
    "no-unreachable": "error",
    "no-dupe-keys": "error",
    "no-duplicate-case": "error",
    "no-self-assign": "error",
    "no-self-compare": "error",
    "use-isnan": "error",
    "valid-typeof": "error",
    "no-var": "warn",
    "array-callback-return": "warn",
    "no-fallthrough": "error",
    "getter-return": "error",
    "no-loss-of-precision": "error",
    "no-promise-executor-return": "error",
    "no-template-curly-in-string": "warn",
}

_ESLINT_CONFIG = {
    "env": {"browser": True, "es2021": True, "node": True, "commonjs": True},
    "parserOptions": {"ecmaVersion": 2021, "sourceType": "module"},
    "rules": _ESLINT_RULES,
}


def _resolve_eslint() -> Optional[str]:
    global _ESLINT_CMD, _ESLINT_RESOLVED
    with _ESLINT_LOCK:
        if _ESLINT_RESOLVED:
            return _ESLINT_CMD
        _ESLINT_RESOLVED = True

        # 1. Local node_modules (Windows .cmd, Unix script)
        for name in ("eslint.cmd", "eslint"):
            candidate = os.path.join(ROOT, "node_modules", ".bin", name)
            if os.path.isfile(candidate):
                _ESLINT_CMD = candidate
                log.info("ESLint found: %s", _ESLINT_CMD)
                return _ESLINT_CMD

        # 2. Global PATH
        found = shutil.which("eslint")
        if found:
            _ESLINT_CMD = found
            log.info("ESLint found on PATH: %s", _ESLINT_CMD)
            return _ESLINT_CMD

        log.info("ESLint not found — JS analysis uses rule-based classifier only")
        return None


def run_eslint(code: str) -> list:
    """Run ESLint on JavaScript snippet. Returns [] if ESLint unavailable."""
    eslint = _resolve_eslint()
    if not eslint:
        return []

    tmp_dir = tmp_code = tmp_cfg = None
    try:
        tmp_dir = tempfile.mkdtemp(prefix="airv_")
        tmp_code = os.path.join(tmp_dir, "snippet.js")
        tmp_cfg = os.path.join(tmp_dir, ".eslintrc.json")

        with open(tmp_code, "w", encoding="utf-8") as f:
            f.write(code)
        with open(tmp_cfg, "w", encoding="utf-8") as f:
            json.dump(_ESLINT_CONFIG, f)

        use_shell = sys.platform == "win32" and eslint.endswith(".cmd")
        cmd = [eslint, "--no-eslintrc", "-c", tmp_cfg, "-f", "json", tmp_code]

        result = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=ANALYSIS_TIMEOUT,
            shell=use_shell,
            encoding="utf-8",
        )

        raw = result.stdout.strip()
        if not raw:
            return []

        try:
            reports = json.loads(raw)
        except json.JSONDecodeError:
            return []

        findings = []
        for report in reports:
            for msg in report.get("messages", []):
                sev = msg.get("severity", 1)
                category = "bug" if sev == 2 else "style"
                severity = "HIGH" if sev == 2 else "LOW"
                rule = msg.get("ruleId") or "eslint"
                findings.append({
                    "line": msg.get("line", 1),
                    "end_line": msg.get("endLine") or msg.get("line", 1),
                    "message": f"{rule}: {msg.get('message', '')}",
                    "category": category,
                    "severity": severity,
                    "tool": "eslint",
                    "confidence": 0.92,
                })
        return findings

    except subprocess.TimeoutExpired:
        log.warning("ESLint timed out after %ds", ANALYSIS_TIMEOUT)
        return []
    except Exception as exc:
        log.warning("ESLint error: %s", exc)
        return []
    finally:
        if tmp_dir:
            try:
                shutil.rmtree(tmp_dir, ignore_errors=True)
            except Exception:
                pass


# ============================================================
# DEDUPLICATION
# ============================================================

_SEV_ORDER = {"HIGH": 0, "MED": 1, "LOW": 2}


def _dedup(raw_findings: list) -> list:
    """Deduplicate by (line, category) keeping highest-severity, then sort bugs first."""
    seen: set = set()
    result = []
    # Process highest-severity first so the best finding per line wins
    for rf in sorted(raw_findings, key=lambda x: (_SEV_ORDER.get(x["severity"], 1), x["line"])):
        key = (rf["line"], rf["category"])
        if key not in seen:
            seen.add(key)
            result.append(rf)
    # Final order: severity descending, then line ascending — bugs surface first
    return sorted(result, key=lambda x: (_SEV_ORDER.get(x["severity"], 1), x["line"]))


# ============================================================
# LEGACY ML HELPERS (kept for BACKEND=baseline/transformer)
# ============================================================

def load_lang_model(lang: str):
    mp = os.path.join(MODELS_DIR, lang, "clf.pkl")
    if not os.path.exists(mp):
        return None, {}
    try:
        model = joblib.load(mp)
        log.info("Loaded baseline model for %s", lang)
    except Exception as exc:
        log.error("Failed to load model %s: %s", mp, exc)
        return None, {}
    thresholds: dict = {}
    thr_path = os.path.join(MODELS_DIR, lang, "thresholds.json")
    if os.path.exists(thr_path):
        try:
            with open(thr_path) as fh:
                thresholds = json.load(fh)["thresholds"]
        except Exception as exc:
            log.warning("Could not load thresholds %s: %s", thr_path, exc)
    return model, thresholds


def load_transformer_stack(lang: str):
    if not _TRANSFORMERS_AVAILABLE:
        return None
    base = os.path.join(MODELS_DIR, lang)
    cls_dir = os.path.join(base, "hf-cls")
    if not os.path.isdir(cls_dir):
        return None
    try:
        cls_tok = AutoTokenizer.from_pretrained(cls_dir)
        cls_model = AutoModelForSequenceClassification.from_pretrained(cls_dir).to(_DEVICE)  # type: ignore
        cls_model.eval()
        expl_dir = os.path.join(base, "hf-explainer")
        expl_tok = expl_model = None
        if os.path.isdir(expl_dir):
            expl_tok = AutoTokenizer.from_pretrained(expl_dir)
            expl_model = AutoModelForSeq2SeqLM.from_pretrained(expl_dir).to(_DEVICE)  # type: ignore
            expl_model.eval()
        log.info("Loaded transformer stack for %s (device=%s)", lang, _DEVICE)
        return {"cls_tok": cls_tok, "cls_model": cls_model, "expl_tok": expl_tok, "expl_model": expl_model}
    except Exception as exc:
        log.error("Failed to load transformer for %s: %s", lang, exc)
        return None


def _transformer_predict(stack: dict, code: str):
    tok, model = stack["cls_tok"], stack["cls_model"]
    inputs = tok(code, return_tensors="pt", truncation=True, max_length=256)
    inputs = {k: v.to(_DEVICE) for k, v in inputs.items()}
    with torch.no_grad():  # type: ignore
        logits = model(**inputs).logits  # type: ignore
        probs = torch.softmax(logits, dim=-1)[0].cpu().numpy()  # type: ignore
    classes = (
        [model.config.id2label[i] for i in range(len(probs))]
        if hasattr(model.config, "id2label")
        else ["clean", "style", "bug"]
    )
    idx = int(np.argmax(probs))
    return str(classes[idx]), float(probs[idx]), probs, classes


def _transformer_explain(stack: dict, label: str, lang: str, code: str) -> str:
    expl_tok, expl_model = stack.get("expl_tok"), stack.get("expl_model")
    if expl_tok is None or expl_model is None:
        return _template_explain(label, lang)
    prompt = f"{lang} code:\n{code}\n\nShort review:"
    inputs = expl_tok(prompt, return_tensors="pt", truncation=True, max_length=256)
    inputs = {k: v.to(_DEVICE) for k, v in inputs.items()}
    with torch.no_grad():  # type: ignore
        out = expl_model.generate(**inputs, max_new_tokens=64, num_beams=4, early_stopping=True)  # type: ignore
    return expl_tok.decode(out[0], skip_special_tokens=True).strip()


# ============================================================
# APP
# ============================================================

app = FastAPI(
    title="AIReviewHub API",
    version="1.0",
    description="AI-assisted code review for Python & JavaScript.",
)

# Exact paths that bypass API-key auth. Previously this was
# path.endswith("/health"), a substring test standing in for a route match.
_AUTH_EXEMPT_PATHS = {"/v1/health"}

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization", "X-API-Key"],
)


@app.middleware("http")
async def _security_middleware(request: Request, call_next):
    if API_KEY and request.url.path not in _AUTH_EXEMPT_PATHS:
        # compare_digest keeps the comparison constant-time so the key cannot be
        # recovered by timing successive requests.
        if not secrets.compare_digest(request.headers.get("X-API-Key", ""), API_KEY):
            return JSONResponse(
                status_code=401,
                content={"detail": "Invalid or missing API key."},
            )
    client_ip = _client_ip(request)
    if _is_rate_limited(client_ip):
        return JSONResponse(
            status_code=429,
            content={"detail": "Too many requests. Please wait before retrying."},
            headers={"Retry-After": "60"},
        )
    return await call_next(request)


# ---------- load legacy ML models at startup (only when needed) ----------
BASELINE_MODELS: dict = {}
TRANSFORMER_MODELS: dict = {}

if BACKEND in {"baseline", "transformer", "hybrid"}:
    for _lang in ["python", "javascript"]:
        _model, _thresholds = load_lang_model(_lang)
        if _model is not None:
            BASELINE_MODELS[_lang] = (_model, _thresholds)
        if BACKEND in {"transformer", "hybrid"}:
            _stack = load_transformer_stack(_lang)
            if _stack is not None:
                TRANSFORMER_MODELS[_lang] = _stack

_resolve_eslint()  # resolve ESLint path at startup

log.info(
    "Startup complete | backend=%s | groq=%s | eslint=%s | baseline=%s | device=%s",
    BACKEND,
    bool(GROQ_API_KEY),
    bool(_ESLINT_CMD),
    list(BASELINE_MODELS.keys()),
    _DEVICE,
)


# ============================================================
# PYDANTIC MODELS
# ============================================================

class SnippetReq(BaseModel):
    lang: str
    file_path: Optional[str] = None
    code: str
    mode: str = "PRO"

    @field_validator("lang")
    @classmethod
    def _validate_lang(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in {"python", "javascript"}:
            raise ValueError("lang must be 'python' or 'javascript'")
        return v

    @field_validator("code")
    @classmethod
    def _validate_code(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("code must not be empty")
        if len(v) > MAX_CODE_SIZE:
            raise ValueError(f"code exceeds maximum size of {MAX_CODE_SIZE} characters")
        return v


class Finding(BaseModel):
    file_path: str
    line_start: int
    line_end: int
    category: str
    severity: str
    confidence: float
    explanation: str


class ReviewResp(BaseModel):
    review_id: str
    findings: list[Finding]
    latency_ms: int


# ============================================================
# CORE REVIEW LOGIC
# ============================================================

def _run_review(req: SnippetReq) -> ReviewResp:
    t0 = time.time()
    lang = req.lang
    code = req.code
    total_lines = max(1, code.count("\n") + 1)
    file_path = req.file_path or "snippet"

    # Cache lookup
    cache_key = hashlib.sha256(f"{lang}:{code}".encode()).hexdigest()
    cached = _cache_get(cache_key)
    if cached is not None:
        log.info("Cache hit | %s | len=%d", lang, len(code))
        updated = [Finding(**{**f.model_dump(), "file_path": file_path}) for f in cached["findings"]]
        return ReviewResp(
            review_id=str(uuid.uuid4()),
            findings=updated,
            latency_ms=cached["latency_ms"],
        )

    raw_findings: list = []

    # ── Step 1: deterministic rule-based pass ──
    rule_label, rule_reason, rule_ls, rule_le = rule_classify(code, lang)
    if rule_label:
        raw_findings.append({
            "line": rule_ls,
            "end_line": rule_le,
            "message": rule_reason,
            "category": rule_label,
            "severity": "HIGH" if rule_label == "bug" else "LOW",
            "tool": "rules",
            "confidence": 0.95,
        })

    # ── Step 2: static analysis ──
    if BACKEND in ("static", "hybrid"):
        if lang == "python":
            raw_findings.extend(run_pyflakes(code))
            raw_findings.extend(run_pylint(code))
        elif lang == "javascript":
            eslint_results = run_eslint(code)
            raw_findings.extend(eslint_results)

    # ── Step 3: legacy ML (baseline / transformer) ──
    elif BACKEND in ("baseline", "transformer"):
        use_transformer = BACKEND == "transformer" and lang in TRANSFORMER_MODELS
        if use_transformer:
            stack = TRANSFORMER_MODELS[lang]
            label, prob, probs, classes = _transformer_predict(stack, code)
            if lang == "python" and "bug" in classes:
                bug_idx = classes.index("bug")
                clean_idx = classes.index("clean") if "clean" in classes else None
                bug_prob = float(probs[bug_idx])
                clean_prob = float(probs[clean_idx]) if clean_idx is not None else 0.0
                bug_threshold = float(os.environ.get("AIREVIEWHUB_BUG_THRESHOLD", 0.75))
                if bug_prob < bug_threshold or bug_prob - clean_prob < 0.15:
                    label, prob = "clean", clean_prob if clean_idx is not None else 1.0 - bug_prob
            expl = _transformer_explain(stack, label, lang, code)
            raw_findings.append({
                "line": 1, "end_line": total_lines,
                "message": expl, "category": label,
                "severity": "HIGH" if label == "bug" else "MED" if label == "style" else "LOW",
                "tool": "transformer", "confidence": float(prob),
            })
        else:
            pair = BASELINE_MODELS.get(lang)
            if pair:
                model, thresholds = pair
                raw_probs = model.predict_proba([code])[0]
                classes = list(model.classes_)
                over = [
                    (raw_probs[i], c)
                    for i, c in enumerate(classes)
                    if raw_probs[i] >= float(thresholds.get(c, 0.5))
                ]
                if over:
                    prob, label = max(over)
                else:
                    best = int(np.argmax(raw_probs))
                    prob, label = float(raw_probs[best]), classes[best]
                raw_findings.append({
                    "line": 1, "end_line": total_lines,
                    "message": _template_explain(label, lang),
                    "category": label,
                    "severity": "HIGH" if label == "bug" else "MED" if label == "style" else "LOW",
                    "tool": "baseline", "confidence": float(prob),
                })

    # ── Step 4: deduplicate ──
    raw_findings = _dedup(raw_findings)[:MAX_FINDINGS]

    # ── Step 5: get explanations (Groq or template) ──
    if raw_findings:
        explanations = _groq_explain_batch(code, lang, raw_findings)
        findings = [
            Finding(
                file_path=file_path,
                line_start=rf["line"],
                line_end=rf.get("end_line", rf["line"]),
                category=rf["category"],
                severity=rf["severity"],
                confidence=min(1.0, max(0.0, rf.get("confidence", 0.90))),
                explanation=explanations[i],
            )
            for i, rf in enumerate(raw_findings)
        ]
    else:
        # No issues found — return clean
        clean_msg = "No issues detected in this snippet."
        clean_expl = _groq_explain_batch(code, lang, [{"line": 1, "message": clean_msg, "category": "clean"}])
        findings = [
            Finding(
                file_path=file_path,
                line_start=1,
                line_end=total_lines,
                category="clean",
                severity="LOW",
                confidence=0.90,
                explanation=clean_expl[0] if clean_expl else _template_explain("clean", lang),
            )
        ]

    result = ReviewResp(
        review_id=str(uuid.uuid4()),
        findings=findings,
        latency_ms=int((time.time() - t0) * 1000),
    )
    _cache_set(cache_key, {"findings": result.findings, "latency_ms": result.latency_ms})
    log.info(
        "Reviewed | %s | len=%d | findings=%d | backend=%s | %.0fms",
        lang, len(code), len(findings), BACKEND, result.latency_ms,
    )
    return result


# ============================================================
# ENDPOINTS
# ============================================================

@app.get("/v1/health")
def health():
    # In static mode both languages are always supported via pylint/pyflakes/ESLint
    static_langs = ["python", "javascript"] if BACKEND in ("static", "hybrid") else []
    return {
        "ok": True,
        "version": app.version,
        "uptime_s": round(time.time() - _START_TIME, 1),
        "models_dir": MODELS_DIR,
        "backend": BACKEND,
        "device": _DEVICE,
        "groq_enabled": bool(GROQ_API_KEY),
        "groq_model": GROQ_MODEL if GROQ_API_KEY else None,
        "eslint_available": bool(_ESLINT_CMD),
        "python_clf_exists": os.path.exists(os.path.join(MODELS_DIR, "python", "clf.pkl")),
        "javascript_clf_exists": os.path.exists(os.path.join(MODELS_DIR, "javascript", "clf.pkl")),
        "baseline_loaded": static_langs or list(BASELINE_MODELS.keys()),
        "transformer_loaded": list(TRANSFORMER_MODELS.keys()),
        "transformers_available": _TRANSFORMERS_AVAILABLE,
        "cache_entries": len(_cache),
        "rate_limit_rpm": MAX_RPM,
    }


@app.post("/v1/review/snippet", response_model=ReviewResp)
async def review_snippet(req: SnippetReq):
    loop = asyncio.get_event_loop()
    try:
        result = await loop.run_in_executor(_EXECUTOR, _run_review, req)
    except Exception as exc:
        log.error("Review failed: %s", exc, exc_info=True)
        raise HTTPException(status_code=500, detail="Review failed. Please try again.")
    return result
