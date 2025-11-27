# model/service/main.py
import os, time, uuid, json, joblib
import numpy as np

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

# Optional transformers backend (Phase 5)
try:  # pragma: no cover - soft dependency
    import torch
    from transformers import (
        AutoTokenizer,
        AutoModelForSequenceClassification,
        AutoModelForSeq2SeqLM,
    )

    _TRANSFORMERS_AVAILABLE = True
except Exception:  # pragma: no cover
    torch = None  # type: ignore
    AutoTokenizer = AutoModelForSequenceClassification = AutoModelForSeq2SeqLM = None  # type: ignore
    _TRANSFORMERS_AVAILABLE = False


# --- paths & config ---
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
MODELS_DIR = os.environ.get("AIREVIEWHUB_MODELS_DIR") or os.path.join(ROOT, "models")
BACKEND = os.environ.get("AIREVIEWHUB_BACKEND", "baseline").lower()
_DEVICE = "cuda" if _TRANSFORMERS_AVAILABLE and torch.cuda.is_available() else "cpu"  # type: ignore
BUG_THRESHOLD_DEFAULT = 0.01  # very loose threshold to reduce clean bias


def explain_baseline(label, lang, code, msgs=None):
    msgs = msgs or []
    if label == "style":
        return (
            f"Style suggestions: {'; '.join(msgs[:3])}."
            if msgs
            else "Style suggestions: naming consistency, unused vars, and small focused functions."
        )
    if label == "bug":
        return (
            "Potential logic boundary/comparison issue; verify ranges & conditionals."
            if lang == "python"
            else "Potential logic/robustness issue; prefer strict equality and verify condition polarity."
        )
    return "No obvious issues. Consider docstrings, tests, and minor refactors."


def load_lang_model(lang):
    """Load baseline sklearn model + per-class thresholds."""
    mp = os.path.join(MODELS_DIR, lang, "clf.pkl")
    model = joblib.load(mp) if os.path.exists(mp) else None
    thr_path = os.path.join(MODELS_DIR, lang, "thresholds.json")
    thresholds = {}
    if os.path.exists(thr_path):
        try:
            thresholds = json.load(open(thr_path))["thresholds"]
        except Exception:
            thresholds = {}
    return model, thresholds


def load_transformer_stack(lang):
    """
    Load optional transformer classifier + explainer for a language.
    Layout (relative to MODELS_DIR/lang):
      - hf-cls/        -> AutoModelForSequenceClassification
      - hf-explainer/  -> AutoModelForSeq2SeqLM (optional)
    """
    if not _TRANSFORMERS_AVAILABLE:
        return None

    base = os.path.join(MODELS_DIR, lang)
    cls_dir = os.path.join(base, "hf-cls")
    if not os.path.isdir(cls_dir):
        return None

    cls_tok = AutoTokenizer.from_pretrained(cls_dir)
    cls_model = AutoModelForSequenceClassification.from_pretrained(cls_dir).to(_DEVICE)  # type: ignore
    cls_model.eval()

    expl_dir = os.path.join(base, "hf-explainer")
    expl_tok = expl_model = None
    if os.path.isdir(expl_dir):
        expl_tok = AutoTokenizer.from_pretrained(expl_dir)
        expl_model = AutoModelForSeq2SeqLM.from_pretrained(expl_dir).to(_DEVICE)  # type: ignore
        expl_model.eval()

    return {
        "cls_tok": cls_tok,
        "cls_model": cls_model,
        "expl_tok": expl_tok,
        "expl_model": expl_model,
    }


def transformer_predict(stack, code: str):
    """Return (label, prob, all_probs, classes) from transformer classifier."""
    tok = stack["cls_tok"]
    model = stack["cls_model"]
    inputs = tok(
        code,
        return_tensors="pt",
        truncation=True,
        max_length=256,
    )
    inputs = {k: v.to(_DEVICE) for k, v in inputs.items()}
    with torch.no_grad():  # type: ignore
        logits = model(**inputs).logits  # type: ignore
        probs = torch.softmax(logits, dim=-1)[0].cpu().numpy()  # type: ignore

    if hasattr(model.config, "id2label"):
        classes = [model.config.id2label[i] for i in range(len(probs))]  # type: ignore
    else:
        classes = ["clean", "style", "bug"]

    idx = int(np.argmax(probs))
    label = str(classes[idx])
    return label, float(probs[idx]), probs, classes


def rule_based_bug_hint(code: str, lang: str) -> tuple[bool, str | None]:
    """
    Simple heuristic for obvious bug patterns; used to override low-confidence clean.
    Returns (flag, reason).
    """
    import re
    import ast
    code_lower = code.lower()
    reasons = []

    def add(reason: str):
        reasons.append(reason)

    # Quick cross-line heuristics
    if "range(" in code and (">=" in code or "<=" in code or "==" in code):
        add("Potential boundary/off-by-one risk in loop range/conditions.")
    if lang != "python" and ("length" in code and ("<=" in code or "==" in code)):
        add("Potential off-by-one around array length; check loop bounds.")
    if lang != "python" and "if" in code and "=" in code and "==" not in code and "===" not in code:
        add("Assignment inside conditional; likely `==`/`===` intended.")
    if "todo" in code_lower or "fixme" in code_lower:
        add("TODO/FIXME left in code.")
    if "assert false" in code_lower or "assert(false)" in code_lower:
        add("Disabled code path with assert false.")

    if lang == "python":
        try:
            tree = ast.parse(code)
            assigned = set()
            used = set()
            assigned_attrs = set()
            used_attrs = set()
            returns_value = False
            returns_none = False
            builtin_names = {"len", "range", "print", "sum", "max", "min", "int", "float", "str", "list", "dict", "set", "tuple"}

            class V(ast.NodeVisitor):
                def visit_Name(self, node: ast.Name):
                    if isinstance(node.ctx, ast.Store):
                        assigned.add(node.id)
                    elif isinstance(node.ctx, ast.Load):
                        used.add(node.id)
                    self.generic_visit(node)

                def visit_arguments(self, node: ast.arguments):
                    for arg in node.args + node.kwonlyargs:
                        assigned.add(arg.arg)
                    if node.vararg:
                        assigned.add(node.vararg.arg)
                    if node.kwarg:
                        assigned.add(node.kwarg.arg)

                def visit_Attribute(self, node: ast.Attribute):
                    full = getattr(node, "attr", None)
                    if isinstance(node.ctx, ast.Store):
                        assigned_attrs.add(full)
                    elif isinstance(node.ctx, ast.Load):
                        used_attrs.add(full)
                    self.generic_visit(node)

                def visit_Return(self, node: ast.Return):
                    nonlocal returns_value, returns_none
                    if node.value is None:
                        returns_none = True
                    else:
                        returns_value = True
                    self.generic_visit(node)

                def visit_FunctionDef(self, node: ast.FunctionDef):
                    for d in node.args.defaults or []:
                        if isinstance(d, (ast.List, ast.Dict, ast.Set)):
                            used.add("__mutable_default__")
                    self.generic_visit(node)

                def visit_ExceptHandler(self, node: ast.ExceptHandler):
                    if node.type is None:
                        used.add("__bare_except__")
                    if len(node.body) == 0 or all(isinstance(b, ast.Pass) for b in node.body):
                        used.add("__empty_except__")
                    self.generic_visit(node)

            V().visit(tree)

            undef = [u for u in used if u not in assigned and u not in builtin_names]
            if undef:
                add(f"Possible use of undefined variable(s): {', '.join(undef[:3])}.")
            if [a for a in used_attrs if a not in assigned_attrs]:
                add("Attribute used before assignment.")
            if "__mutable_default__" in used:
                add("Mutable default argument may cause shared state.")
            if "__bare_except__" in used or "__empty_except__" in used:
                add("Bare/empty except handler hides errors.")
            if returns_none and returns_value:
                add("Inconsistent returns (None vs value).")

            seq_assigned = set()
            seq_assigned.update(assigned)
            seq_assigned.update(builtin_names)

            def collect_assigned(stmt):
                names = []
                for node in ast.walk(stmt):
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                        names.append(node.id)
                return names

            def has_use_before_def(stmt):
                for node in ast.walk(stmt):
                    if isinstance(node, ast.AugAssign) and isinstance(node.target, ast.Name):
                        nm = node.target.id
                        if nm not in seq_assigned:
                            return nm
                    if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                        nm = node.id
                        if nm not in seq_assigned:
                            return nm
                return None

            for stmt in tree.body:
                ub = has_use_before_def(stmt)
                if ub:
                    add(f"Variable '{ub}' used before assignment.")
                seq_assigned.update(collect_assigned(stmt))
        except SyntaxError:
            add("Syntax error while parsing.")
        except Exception:
            pass

        if "return None" in code and re.search(r"\b=\s*\w+", code):
            add("Function assigns values but returns None.")
        if re.search(r"len\(.*\)\s*/\s*\w+", code):
            add("Length divided with /; consider integer division.")

        py_patterns = [
            (r"for\s+\w+\s+in\s+range\(.*<=.*len", "Potential off-by-one upper bound."),
            (r"if\s+\w+\s*>=\s*len", "Boundary check may be too late (>= len)."),
            (r"range\(\s*len\(.*\)\s*\)", "Iterating full length; double-check bounds."),
            (r"if\s+\w+\s*>?=+\s*\w+", "Condition may be too loose."),
            (r"\bassert\s+False\b", "Assert False left in code."),
            (r"\bTODO\b|\bFIXME\b", "TODO/FIXME left in code."),
            (r"\breturn\s+None\b", "Explicit None return may hide missing value."),
            (r"\bpass\b", "Empty block with pass."),
            (r"\btotal\s*\+\=", "Accumulator may be used before init."),
            (r"\bvalue\s*\+\=", "Value may be used before init."),
        ]
        for pat, reason in py_patterns:
            if re.search(pat, code):
                add(reason)
    else:
        js_patterns = [
            (r"\bfor\s*\(.*<=\s*.*\.length", "Potential off-by-one loop over length."),
            (r"==\s*.*\.length", "Loose equality to length; prefer strict compare."),
            (r"i\s*==\s*n", "Loose equality in loop condition."),
            (r"!==?\s*true", "Suspicious negation pattern."),
            (r"\bif\s*\([^)]*=[^=][^)]*\)", "Assignment in conditional."),
            (r"total\s*\+\=\s*\w+", "Accumulator may be used before init."),
            (r"value\s*[+\\-*/]=?", "Variable 'value' likely undefined."),
            (r"\breturn\s+undefined\b", "Explicit undefined return."),
            (r"==\s*null", "Loose null check."),
            (r"\bvar\s+\w+\s*;", "Declared but unused variable."),
            (r"\bconsole\\.log\\(", "Debug logging left in."),
            (r"\\bPromise\\.all\\(", "Promise.all used; ensure error handling."),
        ]
        for pat, reason in js_patterns:
            if re.search(pat, code):
                add(reason)

    if reasons:
        return True, reasons[0]
    return False, None


def transformer_explain(stack, label: str, lang: str, code: str) -> str:
    """Generate explanation using seq2seq explainer if available; fall back to baseline text."""
    expl_tok = stack.get("expl_tok")
    expl_model = stack.get("expl_model")
    if expl_tok is None or expl_model is None:
        return explain_baseline(label, lang, code)

    prompt = f"{lang} code:\n{code}\n\nShort review:"
    inputs = expl_tok(
        prompt,
        return_tensors="pt",
        truncation=True,
        max_length=256,
    )
    inputs = {k: v.to(_DEVICE) for k, v in inputs.items()}
    with torch.no_grad():  # type: ignore
        out = expl_model.generate(
            **inputs,  # type: ignore
            max_new_tokens=64,
            num_beams=4,
            early_stopping=True,
        )
    text = expl_tok.decode(out[0], skip_special_tokens=True)
    return text.strip()


# --- app ---
app = FastAPI(title="AIReviewHub API", version="0.3")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# load models on startup
BASELINE_MODELS = {}
TRANSFORMER_MODELS = {}
for lang in ["python", "javascript"]:
    mp = os.path.join(MODELS_DIR, lang, "clf.pkl")
    if os.path.exists(mp):
        BASELINE_MODELS[lang] = load_lang_model(lang)
    if BACKEND in {"transformer", "hybrid"}:
        stack = load_transformer_stack(lang)
        if stack is not None:
            TRANSFORMER_MODELS[lang] = stack

class SnippetReq(BaseModel):
    lang: str                 # "python" | "javascript"
    file_path: str | None = None
    code: str
    mode: str = "PRO"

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

@app.get("/v1/health")
def health():
    return {
        "ok": True,
        "models_dir": MODELS_DIR,
        "backend": BACKEND,
        "python_clf_exists": os.path.exists(os.path.join(MODELS_DIR, "python", "clf.pkl")),
        "javascript_clf_exists": os.path.exists(os.path.join(MODELS_DIR, "javascript", "clf.pkl")),
        "baseline_loaded": [k for k in BASELINE_MODELS.keys()],
        "transformer_loaded": [k for k in TRANSFORMER_MODELS.keys()],
        "transformers_available": _TRANSFORMERS_AVAILABLE,
    }

@app.post("/v1/review/snippet", response_model=ReviewResp)
def review_snippet(req: SnippetReq):
    t0 = time.time()
    lang = req.lang.lower().strip()
    code = req.code

    use_transformer = BACKEND in {"transformer", "hybrid"} and lang in TRANSFORMER_MODELS
    label: str
    prob: float

    if use_transformer:
        stack = TRANSFORMER_MODELS[lang]
        label, prob, probs, classes = transformer_predict(stack, code)
        heuristic_flag, heuristic_reason = rule_based_bug_hint(code, lang)

        # Hard override: if heuristic flags a bug, force bug with high confidence
        if heuristic_flag:
            if "bug" in classes:
                bug_idx = classes.index("bug")
                bug_prob = float(probs[bug_idx])
                prob = max(bug_prob, 0.9)
            else:
                prob = 0.9
            label = "bug"

        # If model is too clean-biased, apply a simple bug threshold override
        bug_threshold = float(os.environ.get("AIREVIEWHUB_BUG_THRESHOLD", BUG_THRESHOLD_DEFAULT))
        if "bug" in classes:
            bug_idx = classes.index("bug")
            bug_prob = float(probs[bug_idx])
            if bug_prob >= bug_threshold:
                label = "bug"
                prob = bug_prob

        if label == "bug" and heuristic_flag and heuristic_reason:
            expl = heuristic_reason
        else:
            expl = transformer_explain(stack, label, lang, code)
    else:
        pair = BASELINE_MODELS.get(lang)
        if pair is None:
            finding = Finding(
                file_path=req.file_path or "snippet",
                line_start=1,
                line_end=max(1, code.count("\n") + 1),
                category="clean",
                severity="LOW",
                confidence=0.5,
                explanation=explain_baseline("clean", lang, code),
            )
            return ReviewResp(
                review_id=str(uuid.uuid4()),
                findings=[finding],
                latency_ms=int((time.time() - t0) * 1000),
            )

        model, thresholds = pair
        probs = model.predict_proba([code])[0]
        classes = list(model.classes_)

        # thresholding
        over = []
        for i, c in enumerate(classes):
            thr = float(thresholds.get(c, 0.5))
            if probs[i] >= thr:
                over.append((probs[i], c))
        if over:
            prob, label = max(over)
        else:
            i = int(np.argmax(probs))
            prob, label = float(probs[i]), classes[i]

        heuristic_flag, heuristic_reason = rule_based_bug_hint(code, lang)
        if label == "clean" and heuristic_flag:
            label = "bug"
            prob = max(prob, max(0.75, float(os.environ.get("AIREVIEWHUB_BUG_CONF_MIN", 0.65))))

        expl = heuristic_reason if (label == "bug" and heuristic_flag and heuristic_reason) else explain_baseline(label, lang, code)

    finding = Finding(
        file_path=req.file_path or "snippet",
        line_start=1,
        line_end=max(1, code.count("\n") + 1),
        category=label,
        severity="MED" if label in ["bug", "style"] else "LOW",
        confidence=float(prob),
        explanation=expl,
    )
    return ReviewResp(
        review_id=str(uuid.uuid4()),
        findings=[finding],
        latency_ms=int((time.time() - t0) * 1000),
    )
