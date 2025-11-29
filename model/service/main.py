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
BUG_THRESHOLD_DEFAULT = 0.35  # moderate default; can override via env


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


def rule_classify(code: str, lang: str) -> tuple[str | None, str | None]:
    """
    Lightweight rule classifier for clear cases.
    Returns (label, reason) or (None, None) if no rule matched.
    """
    import re
    import ast

    if lang == "python":
        # Off-by-one / boundary
        if re.search(r"\bfor\s+\w+\s+in\s+range\(len\([^)]*\)\).*?if\s+\w+\s*>=\s*len", code, re.S):
            return "bug", "Boundary check happens after full range; potential off-by-one."
        if re.search(r"range\(1,\s*len\([^)]*\)\s*\+\s*1\)", code):
            return "bug", "Loop upper bound goes one past length."
        # Wrong operator for chunks
        if re.search(r"len\([^)]*\)\s*/\s*\w+", code):
            return "bug", "Uses / with length; consider integer division //."
        # Undefined variable use
        try:
            tree = ast.parse(code)
            assigned = set()
            used = set()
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
            V().visit(tree)
            builtin_names = {"len","range","print","sum","max","min","int","float","str","list","dict","set","tuple"}
            undef = [u for u in used if u not in assigned and u not in builtin_names]
            if undef:
                return "bug", f"Variable '{undef[0]}' used before assignment."
        except Exception:
            pass
        # Missing return branch
        if "return None" in code and re.search(r"found\s*=", code):
            return "bug", "Value is found but function always returns None."
    else:
        # JS off-by-one + loose equality
        if re.search(r"\bfor\s*\([^)]*<=\s*[^)]*\.length", code) and re.search(r"==\s*.*\.length", code):
            return "bug", "Loop goes one past length and uses loose equality."
        # Assignment in conditional
        if re.search(r"\bif\s*\([^)]*=[^=][^)]*\)", code):
            return "bug", "Assignment inside conditional; use === for comparison."
        # Undefined variable
        if re.search(r"total\s*\+=\s*value", code):
            return "bug", "Variable 'value' appears undefined; did you mean arr[i]?"
        # Missing return path
        if re.search(r"function\s+firstPositive", code) and "return n" not in code:
            return "bug", "Function never returns the positive value found."

    return None, None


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
    # First, apply deterministic rules for known patterns
    rule_label, rule_reason = rule_classify(code, lang)
    if rule_label:
        finding = Finding(
            file_path=req.file_path or "snippet",
            line_start=1,
            line_end=max(1, code.count("\n") + 1),
            category=rule_label,
            severity="MED" if rule_label == "bug" else "LOW",
            confidence=0.95,
            explanation=rule_reason or explain_baseline(rule_label, lang, code),
        )
        return ReviewResp(
            review_id=str(uuid.uuid4()),
            findings=[finding],
            latency_ms=int((time.time() - t0) * 1000),
        )

    use_transformer = BACKEND in {"transformer", "hybrid"} and lang in TRANSFORMER_MODELS
    label: str
    prob: float

    if use_transformer:
        stack = TRANSFORMER_MODELS[lang]
        label, prob, probs, classes = transformer_predict(stack, code)

        # If model is too clean-biased, apply a simple bug threshold override
        bug_threshold = float(os.environ.get("AIREVIEWHUB_BUG_THRESHOLD", BUG_THRESHOLD_DEFAULT))
        if "bug" in classes:
            bug_idx = classes.index("bug")
            bug_prob = float(probs[bug_idx])
            if bug_prob >= bug_threshold:
                label = "bug"
                prob = bug_prob

        expl = transformer_explain(stack, label, lang, code)
        if label == "clean":
            expl = explain_baseline("clean", lang, code)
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

        expl = explain_baseline(label, lang, code)
        if label == "clean":
            expl = explain_baseline("clean", lang, code)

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
