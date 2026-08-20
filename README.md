# AIReviewHub – AI-Assisted Code Review Platform

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

AIReviewHub is a local, end‑to‑end pipeline for analyzing Python and JavaScript code snippets. It trains ML models to detect **bugs**, **style issues**, and **clean code**, and serves explainable feedback through a FastAPI backend and a React + Monaco frontend.

The project is organized in **phases** that correspond to a typical ML system lifecycle, from data collection to advanced transformer models and evaluation.

---

## Pull request review

The analysis runs as a GitHub Action and posts findings as inline review
comments on the lines a pull request actually changed.

```yaml
# .github/workflows/pr-review.yml — runs on every push to a PR
on:
  pull_request:
    types: [opened, synchronize, reopened]
```

Run it by hand against any PR:

```bash
GITHUB_TOKEN=$(gh auth token) python -m model.review.pr \
    --repo owner/name --pr 42 --dry-run
```

**Files are analysed whole; comments are scoped to changed lines.** A diff hunk
is a fragment with its imports missing, which is precisely what caused an 80%
false positive rate before it was fixed. Fetching the full file restores that
context, and `scope_to_diff()` then drops anything the pull request did not
touch. Context for accuracy, diff scope for relevance.

Other behaviour worth knowing:

- Posts one review, not one notification per finding.
- Reruns delete this tool's earlier comments before posting, so pushing three
  times does not triple them. Human comments are never touched.
- `event: "COMMENT"`, never `REQUEST_CHANGES` — a static analyser informs a
  reviewer, it does not block a merge.
- Only `bug`-category findings become inline comments; style notes are collapsed
  into the review body.
- Test, vendor and generated paths are skipped.

---

## Measured results

The numbers below come from `evals/run_pipeline_eval.py`, which scores the
analysis path that actually serves requests. Raw output is committed under
`results/`.

**Evaluation set** — 164 real functions mined from ten permissively-licensed
libraries (requests, click, httpx, black, typer, lodash, axios, express, chalk,
got) plus 20 defect cases written by hand. Deliberately not CodeSearchNet: the
training splits come from there.

| Metric | Value | Meaning |
|---|---|---|
| False positive rate | **4.9%** | Real library functions drawing a bug finding (8/164) |
| Detection rate | **100%** | Seeded defects found (20/20) |
| Line accuracy | **90%** | Of those detected, flagged on the exact line |
| Latency p50 / p95 | **12 ms / 412 ms** | Analysis only, excluding the LLM call |

The false positive rate was **80.5%** before fragment-aware analysis was added.
Static analysers assume a complete module, so every reference to a module-level
import in a pasted function was reported as an undefined-name bug. See
[`docs/DECISIONS.md`](docs/DECISIONS.md) D6.

### Classifier results, for reference

These models are **not** in the serving path. Measured on the held-out split:

| Model | Python | JavaScript |
|---|---|---|
| TF-IDF + LogisticRegression | 0.229 macro-F1 | **0.911 macro-F1** |
| Fine-tuned transformer | 0.426 macro-F1 | 0.573 macro-F1 |

The cheap baseline beat fine-tuned GraphCodeBERT on JavaScript, so the cheap one
was kept and the transformers were benched. The Python baseline is broken for a
known and documented reason (D2). Neither number should be read without
[`docs/DECISIONS.md`](docs/DECISIONS.md).

### Reproducing

```bash
pip install -r requirements.txt -r requirements-dev.txt
GITHUB_TOKEN=... python evals/mine_corpus.py --per-lang 110
python evals/build_golden.py
python evals/run_pipeline_eval.py
```

---

## Repository Layout

- `requirements.txt` – serving dependencies (API, static analysers, Groq, baseline).
- `requirements-train.txt` – training/dataset dependencies (torch, transformers, datasets).
- `requirements-dev.txt` – test and lint dependencies.
- `download_hf_dataset.py` – Phase 1: download raw Python/JS code from `code_search_net`.
- `scripts/`
  - `py_syntax_filter.py` – keep only syntactically valid Python files.
  - `py_lint_export.py` – run `flake8` and export style findings to JSONL.
  - `js_lint_export.py` – run `eslint` and export style findings to JSONL.
  - `inject_bugs_python.py` – inject synthetic Python bugs (off‑by‑one, comparison tweaks).
  - `inject_bugs_js.py` – inject JS bugs (loose equality, negated conditions).
  - `make_dataset_json1.py` / `make_dataset_jsonl.py` – build balanced train/val/test JSONL.
  - `stats_report.py` – label counts per split.
  - `js_collect_from_hf.py` – optional JS‑only downloader from `code_search_net`.
- `data/`
  - `python_code/`, `python_code_valid/`, `python_code_buggy/`
  - `javascript_code/`, `js_code_buggy/`
- `datasets/`
  - Intermediate linter outputs (`tmp_py_findings.jsonl`, `tmp_js_findings.jsonl`).
  - Final splits: `train.jsonl`, `val.jsonl`, `test.jsonl`.
- `model/`
  - `train_baseline.py` – TF‑IDF + LogisticRegression (Python & JS).
  - `eval_baseline.py` – evaluate baseline on test set.
  - `fit_thresholds.py` – per‑class probability thresholds from validation data.
  - `transformer_train.py` – fine‑tune CodeBERT/GraphCodeBERT classifiers.
  - `transformer_train_explainer.py` – fine‑tune CodeT5 explanation generator.
  - `eval_transformer.py` – evaluate transformer classifiers.
  - `service/main.py` – FastAPI service (baseline + optional transformer backend).
- `models/`
  - `<lang>/clf.pkl` – baseline sklearn pipelines.
  - `<lang>/thresholds.json` – per‑class decision thresholds.
  - `<lang>/hf-cls/` – saved transformer classifier (if trained).
  - `<lang>/hf-explainer/` – saved transformer explanation model (if trained).
- `frontend/`
  - Vite + React + TypeScript + MUI + Monaco.
  - `src/api/` – Axios client + Zod schemas.
  - `src/components/` – `CodeReviewForm`, `FindingsList`, `SeverityChip`, `ConfidenceBar`.

---

## Environment Setup (Windows PowerShell)

```powershell
cd C:\Users\<USER>\Projects\AIReviewHub
python -m venv .venv
.\.venv\Scripts\activate
pip install -r requirements.txt
```

> Requires Python 3.12 and a working C/C++ build toolchain for scientific Python packages.

---

## Phase 1 – Data Collection (CodeSearchNet)

Download ~10k Python and JavaScript snippets from the `code_search_net` dataset:

```powershell
python download_hf_dataset.py
# or JS‑only:
python scripts/js_collect_from_hf.py
```

Outputs:

- `data/python_code/*.txt`
- `data/javascript_code/*.txt`

You can control volume by editing `count` in `download_hf_dataset.py` / `js_collect_from_hf.py`.

---

## Phase 2 – Preprocessing & Labeling

1. **Filter valid Python syntax**

```powershell
python scripts/py_syntax_filter.py
```

Produces: `data/python_code_valid/*.txt`

2. **Collect style issues via linters**

Make sure Node + ESLint are available (either globally or via the root `package.json`):

```powershell
# from repo root, once
npm install

python scripts/py_lint_export.py
python scripts/js_lint_export.py
```

Produces:

- `datasets/tmp_py_findings.jsonl`
- `datasets/tmp_js_findings.jsonl`

3. **Inject synthetic bugs**

```powershell
python scripts/inject_bugs_python.py
python scripts/inject_bugs_js.py
```

Produces:

- `data/python_code_buggy/*.txt`
- `data/js_code_buggy/*.txt`

4. **Build balanced JSONL dataset**

```powershell
python scripts/make_dataset_jsonl.py
python scripts/stats_report.py
```

This merges clean, buggy, and style‑labeled pools into a balanced dataset with records like:

```json
{
  "lang": "python",
  "label": "bug",
  "category": "bug",
  "severity": "MED",
  "explanations": ["..."],
  "code": "..." 
}
```

Outputs:

- `datasets/train.jsonl`
- `datasets/val.jsonl`
- `datasets/test.jsonl`

The builder supports an optional `MAX_SAMPLES` env var to cap dataset size:

```powershell
$env:MAX_SAMPLES = "5000"
python scripts/make_dataset_jsonl.py
```

---

## Phase 3 – Baseline Models (TF‑IDF + Logistic Regression)

Train baseline classifiers for Python and JavaScript:

```powershell
python model/train_baseline.py
```

Evaluate on the test split:

```powershell
python model/eval_baseline.py
```

Fit per‑class probability thresholds from the validation set:

```powershell
python model/fit_thresholds.py
```

This writes:

- `models/python/clf.pkl`, `models/python/thresholds.json`
- `models/javascript/clf.pkl`, `models/javascript/thresholds.json`

---

## Phase 4 – FastAPI Service & Frontend UI

### Backend (FastAPI)

Run the API (baseline backend by default):

```powershell
uvicorn model.service.main:app --reload --port 8000
```

Health check:

- `GET http://127.0.0.1:8000/v1/health`

Key fields:

- `backend`: `"baseline"` or `"transformer"` (see Phase 5).
- `baseline_loaded`: list of languages with sklearn models.
- `transformer_loaded`: languages with transformer stacks loaded.

Environment variables:

- `AIREVIEWHUB_MODELS_DIR` – override default `./models` location.
- `AIREVIEWHUB_BACKEND` – `"baseline"`, `"transformer"`, or `"hybrid"`.

### Frontend (React + Vite + MUI + Monaco)

```powershell
cd frontend
npm install
npm run dev
```

Frontend defaults to `VITE_API_URL=http://127.0.0.1:8000` (see `frontend/.env.local`). Visit:

- `http://127.0.0.1:5173`

Features:

- Language selector: Python / JavaScript.
- Mode selector: Beginner / Pro (Beginner adds “why this matters” + “how to fix” text on the client side).
- Monaco editor with basic highlighting + inline markers for the first finding.
- Findings list with category, severity, confidence bar, and multiline explanations.

The UI calls `POST /v1/review/snippet` with body:

```json
{
  "lang": "python",
  "file_path": null,
  "code": "<your snippet>",
  "mode": "BEGINNER"
}
```

The backend responds with a `ReviewResp` containing a `review_id`, `latency_ms`, and a list of `findings`.

---

## Phase 5 – Transformer Models (CodeBERT / GraphCodeBERT / CodeT5)

### Classification (CodeBERT / GraphCodeBERT)

Fine‑tune a transformer encoder on the Phase 2 dataset:

```powershell
# Python classifier (CodeBERT)
python -m model.transformer_train --lang python --model microsoft/codebert-base

# JavaScript classifier (GraphCodeBERT, example)
python -m model.transformer_train --lang javascript --model microsoft/graphcodebert-base
```

Models are saved under:

- `models/python/hf-cls/`
- `models/javascript/hf-cls/`

### Explanation Generation (CodeT5)

Fine‑tune a seq2seq model (e.g. CodeT5) to generate short explanations from code:

```powershell
python -m model.transformer_train_explainer --lang python --model Salesforce/codet5-small
python -m model.transformer_train_explainer --lang javascript --model Salesforce/codet5-small
```

Models are saved under:

- `models/python/hf-explainer/`
- `models/javascript/hf-explainer/`

### Switching the API Backend

To use transformer predictions and decoder‑based explanations in the API, set:

```powershell
$env:AIREVIEWHUB_BACKEND = "transformer"
uvicorn model.service.main:app --reload --port 8000
```

If transformer models are present, `/v1/review/snippet` will:

- Use the transformer classifier for `category` and `confidence`.
- Use the seq2seq explainer (if available) to generate natural‑language explanations, falling back to baseline heuristics otherwise.

`AIREVIEWHUB_BACKEND="hybrid"` enables both stacks and prefers transformers where available, with sklearn as a fallback.

---

## Phase 6 – Evaluation & Reporting

### Baseline vs Transformer

Baseline (already available):

```powershell
python model/eval_baseline.py
```

Transformer evaluation:

```powershell
python -m model.eval_transformer --lang python
python -m model.eval_transformer --lang javascript
```

Both scripts print precision / recall / F1 per label and macro averages. You can redirect the output to files or parse them into tables/plots in a separate notebook or script (e.g., using `pandas` and `matplotlib`).

### Dataset Stats

```powershell
python scripts/stats_report.py
```

Prints label counts per split (train/val/test) to help verify class balance.

---

## Example Snippets for Manual Testing

Python – likely **bug** (off‑by‑one):

```python
def index_of_last(nums):
    for i in range(len(nums)):
        if i >= len(nums):
            return i
    return -1
```

Python – **style** (unused variable):

```python
def compute(a, b):
    temp_value = 0  # unused
    return a*b + 1
```

Python – likely **clean**:

```python
def sum_to_n(n):
    total = 0
    for i in range(n):
        total += i
    return total
```

JavaScript – likely **bug**:

```js
function findIndex(arr){
  for(let i=0;i<=arr.length;i++){
    if(i == arr.length) return i;
  }
}
```

JavaScript – **style** (unused variable):

```js
function calc(x, y){
  const buffer = 10;
  return x + y;
}
```

JavaScript – likely **clean**:

```js
function multiply(a,b){
  return a * b;
}
```

---

## Notes & Tips

- The dataset and models can be large; ensure you have enough disk space and RAM, especially for transformer training.
- Transformer training defaults are intentionally modest (few epochs, small batch sizes) for local experimentation; adjust as needed.
- If `transformers` / `torch` are not installed, the API gracefully falls back to the baseline backend.

