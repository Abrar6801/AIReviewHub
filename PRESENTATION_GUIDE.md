# AIReviewHub - Complete Presentation Guide

## 📋 Table of Contents
1. [30-Second Elevator Pitch](#30-second-elevator-pitch)
2. [5-Minute Overview](#5-minute-overview)
3. [Detailed Explanation](#detailed-explanation)
4. [Demo Script](#demo-script)
5. [Q&A Preparation](#qa-preparation)

---

## 30-Second Elevator Pitch

**"AIReviewHub is an AI-powered code review automation platform. It analyzes Python and JavaScript code to detect bugs, style issues, and clean code using machine learning. It combines fast baseline models with advanced transformer-based AI for explainable, actionable feedback—deployed as a local web service with a React frontend."**

---

## 5-Minute Overview

### 🎯 Problem & Solution
**Problem:** 
- Code reviews are time-consuming and require expertise
- Manual reviews don't scale
- Junior developers miss bugs, senior developers are bottlenecked

**Solution:**
- Automate code quality detection using ML
- Provide explainable feedback (not just predictions)
- Support multiple languages (Python & JavaScript)

### 🏗️ Architecture (3 Layers)

```
┌─────────────────────────────────────────────┐
│     Frontend (React + Monaco Editor)         │
│  - Code input interface with syntax highlight
│  - Findings display with severity/confidence
└──────────────┬──────────────────────────────┘
               │ HTTP REST API
┌──────────────▼──────────────────────────────┐
│     Backend (FastAPI Service)                │
│  - /v1/review/snippet endpoint
│  - Swappable backends (baseline/transformer)
└──────────────┬──────────────────────────────┘
               │
┌──────────────▼──────────────────────────────┐
│     ML Models                                │
│  - Baseline: TF-IDF + Logistic Regression   │
│  - Advanced: CodeBERT + CodeT5              │
└──────────────────────────────────────────────┘
```

### 📊 Dataset Overview
- **Total**: 16,528 samples
- **Source**: Hugging Face CodeSearchNet (20,000 raw files)
- **Split**: 80% train (13,222) / 10% val (1,652) / 10% test (1,654)
- **Balance**: 50/50 bug/clean, 50/50 Python/JavaScript
- **Labels**: Bug, Clean, Style (with severity)

### 🤖 Two Training Approaches
1. **Baseline (Fast)**
   - TF-IDF + Logistic Regression
   - Inference: ~50-100ms
   - Measured macro-F1: **0.911 JavaScript**, **0.229 Python** (see Results)
   - No GPU needed

2. **Transformer (Accurate)**
   - CodeBERT for classification
   - CodeT5 for explanations
   - Inference: ~500-2000ms
   - Measured macro-F1: **0.573 JavaScript**, **0.426 Python** (see Results)
   - GPU recommended

---

## Detailed Explanation

### PART 1: THE PROBLEM (1 minute)

**Start with pain points:**

> "Imagine you're a developer. You push code to GitHub, and a senior engineer has to manually review it. They need to:
> - Read the entire function
> - Understand the logic
> - Spot edge cases and potential bugs
> - Check for style consistency
> - Write detailed feedback
> 
> This takes 30 minutes per review. For a team of 5 developers pushing code daily, that's 2.5 hours per day of review work—that's bottlenecked productivity."

**The solution:**
> "What if AI could do the initial pass? Flag obvious bugs, style issues, point out potential problems. Now the senior engineer only needs to review 20% of the code carefully instead of 100%."

---

### PART 2: THE ARCHITECTURE (2 minutes)

**High-level flow:**

1. **You write code** → Paste into web interface
2. **Frontend** → Sends to API via HTTP
3. **Backend** → Analyzes with ML model
4. **Returns findings** → Bug? Style issue? Clean?
5. **Explanation** → "Here's why this is problematic..."

**Key architectural decisions:**

| Component | Choice | Why |
|-----------|--------|-----|
| Frontend | React + TypeScript | Modern, type-safe, responsive |
| Code Editor | Monaco | VS Code's editor (professional, familiar) |
| Backend | FastAPI | Fast, built-in type validation, async |
| Models | Sklearn + Transformers | Flexibility (fast baseline or accurate transformer) |
| Deployment | Local | No cloud dependency, privacy-first |

---

### PART 3: THE DATA PIPELINE (2-3 minutes)

**Explain the journey of data:**

```
Phase 1: Collection
  └─ Download 20,000 code snippets from CodeSearchNet

Phase 2: Preprocessing
  ├─ Filter syntactically valid Python (9,998 files)
  ├─ Run linters (Flake8, ESLint) → Extract style issues
  └─ Create 3 pools: clean, buggy, style

Phase 3: Synthetic Bug Injection
  ├─ Python bugs: off-by-one, boundary checks, comparisons
  ├─ JS bugs: loose equality (== vs ===), negated conditions
  └─ Creates 4,200 Python + 4,201 JS buggy files

Phase 4: Dataset Creation
  ├─ Merge pools → Balanced dataset
  ├─ Split: 80/10/10 (train/val/test)
  └─ Result: 16,528 JSONL records

Phase 5: Training
  ├─ Baseline: TF-IDF + Logistic Regression
  └─ Advanced: Fine-tune CodeBERT + CodeT5

Phase 6: Evaluation
  └─ Test set metrics (precision, recall, F1)
```

**Key insight about validation:**
> "The validation set is NOT used for training. It's used to optimize decision thresholds. Why? Because a default 50% confidence threshold might not be optimal. We test thresholds from 30% to 90% and pick the one with best F1-score. This prevents us from cheating by testing on training data."

---

### PART 4: THE MODELS (2 minutes)

#### Baseline Model
**How it works:**
1. **Feature Extraction (TF-IDF)**
   - Convert code → numbers
   - Character patterns: `==`, `for`, `if`
   - Word patterns: `range len`, `undefined`

2. **Classification (Logistic Regression)**
   - Linear classifier (simple but effective)
   - Outputs probability: "70% confidence this is a bug"

3. **Calibration**
   - Makes confidence scores reliable
   - Uses 3-fold cross-validation

**Why use this?**
- ✅ Fast (CPU, milliseconds)
- ✅ Interpretable (can see which patterns matter)
- ✅ Strong on JavaScript (0.911 macro-F1 — it beat the fine-tuned transformer)
- ✅ Works without GPU

#### Transformer Model
**How it works:**
1. **Pre-training**
   - CodeBERT trained on billions of code tokens
   - Already understands programming concepts

2. **Fine-tuning**
   - Adapt CodeBERT to your bug/clean classification task
   - Only 2 epochs (quick, prevents overfitting)
   - Uses 13,222 training samples

3. **Explanation Generation**
   - CodeT5 (seq2seq) trained to generate explanations
   - Input: code → Output: "This has an off-by-one error because..."

**Why use this?**
- ⚠️ Did **not** beat the baseline here — see Results for the measured numbers
- ✅ Contextual understanding (understands variable scope, logic flow)
- ✅ Natural language explanations
- ❌ Slower (needs GPU for reasonable speed)

---

### PART 5: TRAINING METHODOLOGY (2 minutes)

**Explain the training process:**

```python
# Step 1: Load Data
train_data = 13,222 samples
val_data = 1,652 samples
test_data = 1,654 samples (untouched until final evaluation)

# Step 2: Train Baseline
model = TF-IDF + Logistic Regression
model.fit(train_data.code, train_data.label)  # Learn patterns
model.save('models/python/clf.pkl')

# Step 3: Fit Thresholds
predictions = model.predict_proba(val_data.code)  # Get confidence scores
best_threshold = find_best_threshold(predictions, val_data.label)
# Example: bug class → 0.65 threshold (need 65% confidence)
save_thresholds('models/python/thresholds.json')

# Step 4: Train Transformer (Optional)
transformer = CodeBERT
transformer.fit(train_data.code, train_data.label)  # 2 epochs
transformer.save('models/python/hf-cls/')

# Step 5: Evaluate
test_predictions = model.predict(test_data.code)  # Final test
print(classification_report(test_data.label, test_predictions))
# Output: Precision, Recall, F1-score per class
```

**Key decisions made:**
- **Balanced classes**: Both baseline and transformers use class_weight="balanced"
- **L2 regularization**: Prevents overfitting
- **Sigmoid calibration**: Baseline probabilities are well-calibrated
- **Early stopping**: Transformers stop when validation loss stops improving

---

### PART 6: HOW IT WORKS IN PRODUCTION (2 minutes)

**When user submits code:**

```
User submits:
  {
    "lang": "python",
    "code": "for i in range(len(arr)):\n  if i >= len(arr):..."
  }

Backend:
  1. Extract features (TF-IDF or transformer tokenizer)
  2. Get prediction & probabilities
  3. Apply decision thresholds
  4. Generate explanation
  5. Format findings

Response:
  {
    "findings": [
      {
        "category": "bug",
        "severity": "MED",
        "confidence": 0.87,
        "explanation": "Boundary check happens after full range; potential off-by-one."
      }
    ],
    "latency_ms": 68
  }

Frontend:
  - Highlight code with markers
  - Show findings with severity badges
  - Display confidence bar (87%)
```

---

### PART 7: KEY METRICS (1 minute)

**Dataset:**
- 16,528 total samples
- 50/50 balanced (bug/clean)
- 50/50 multi-language (Python/JavaScript)
- Proper 80/10/10 split

**Performance (Baseline):**
- Inference speed: 50-100ms per snippet
- No GPU required
- Macro-F1: **0.911 JavaScript**, **0.229 Python** (`model/eval_baseline.py`)

**Performance (Transformer):**
- Inference speed: 500-2000ms per snippet
- GPU recommended
- Macro-F1: **0.573 JavaScript**, **0.426 Python** (`model/eval_transformer.py`)
- Plus natural language explanations

> Neither model is in the serving path. The deployed backend is
> `AIREVIEWHUB_BACKEND=static` — pyflakes, pylint and ESLint, with Groq
> generating the explanations. See "Why the models were benched" below.

---

## Why the models were benched

This is the most useful thing to be able to talk through, so it is written down
rather than left implicit in the code.

**What happened.** Four transformers were fine-tuned: CodeBERT and
GraphCodeBERT classifiers for Python and JavaScript, and two CodeT5 explanation
generators. They were evaluated against the TF-IDF + LogisticRegression
baseline on the same held-out split. On JavaScript the baseline won —
0.911 macro-F1 against 0.860. So the expensive model was taken out of the
serving path and the cheap one kept.

**Why the Python numbers are bad.** `models/python/clf.pkl` was trained against
a label scheme that no longer exists. Its `classes_` are `['bug', 'style']`,
with no `clean` class, so it cannot correctly label any of the 401 clean test
samples. The dataset was regenerated five days after that model was trained and
it was never retrained. The JavaScript model survived because its
`['bug', 'clean']` schema still matches.

**Why the `clean` class vanished.** `download_hf_dataset.py` wrote each file
with `f.write(code)` and no trailing newline. flake8 then emitted W292 ("no
newline at end of file") on **every one of the 9,998 files**. Since the labeller
marks a file `style` if it has any finding and `clean` otherwise, a one-byte
file-writing detail erased an entire label class. The `style` class is still
referenced in `id2label`, in the eval script's `LABELS`, and in the frontend
enum, but has zero rows in every split — which is what drags the 3-class
macro-F1 down.

**Why the CodeT5 explainer was dropped.** It trained on the `explanations`
field, which contains three distinct strings across the entire corpus. A
seq2seq model given three targets can only ever produce three sentences. That
is a labelling failure, not a tuning failure, and it is why an LLM generates
the explanations instead.

**What ships instead.** Deterministic rules, then pyflakes/pylint for Python
and ESLint for JavaScript, then one batched Groq call that turns the raw
findings into one sentence each, with a template fallback on any failure.

**What is honestly still missing.** Every number above evaluates a classifier
that is not in the request path. There is no measurement yet of the pipeline
that actually answers requests — no line-level precision, no false-positive
rate on clean code. A hand-labelled evaluation set is the next piece of work.

---

## Demo Script

### Setup
```bash
# Terminal 1: Backend
cd c:\Users\moham\Projects\AIReviewHub
uvicorn model.service.main:app --port 8000

# Terminal 2: Frontend
cd c:\Users\moham\Projects\AIReviewHub\frontend
npm run dev
# Visit http://localhost:5173
```

### Demo 1: Bug Detection (Python)
**Code to paste:**
```python
def index_of_last(nums):
    for i in range(len(nums)):
        if i >= len(nums):  # BUG: always false!
            return i
    return -1
```

**Expected:** 🐛 Bug (HIGH confidence)  
**Explanation:** "Boundary check happens after full range; potential off-by-one."

**Talk about:** 
- "This is a classic off-by-one error. The loop goes from 0 to len(nums)-1, so i will never reach len(nums)."
- "The model detected this pattern using TF-IDF features."

---

### Demo 2: Style Issue (Python)
**Code to paste:**
```python
def compute(a, b):
    unused_variable = 0  # STYLE: unused
    return a * b
```

**Expected:** 📝 Style (MEDIUM confidence)  
**Explanation:** "Unused variable: consider removing it."

**Talk about:**
- "Style issues are caught by linters like Flake8."
- "The model learns to recognize these patterns."

---

### Demo 3: Clean Code (JavaScript)
**Code to paste:**
```javascript
function multiply(a, b) {
  return a * b;
}
```

**Expected:** ✅ Clean (LOW confidence or no findings)  
**Explanation:** "No obvious issues."

**Talk about:**
- "Simple, well-written code passes the check."

---

### Demo 4: Switch to Transformer (Optional)
**If transformer models are trained:**
```bash
$env:AIREVIEWHUB_BACKEND = "transformer"
# Restart API
```

**Show:**
- Same code generates slightly different explanations
- Transformer generates more natural language
- Slower but more accurate

---

## Q&A Preparation

### Q1: How accurate is the model?

**Answer:**
> "Measured on the held-out test set: the TF-IDF baseline gets 0.911 macro-F1 on JavaScript and the fine-tuned GraphCodeBERT gets 0.860 on the same split. The cheap model won, so that's the one that stayed.
>
> Python is a different story — the baseline scores 0.229, and I can tell you exactly why. The committed `models/python/clf.pkl` has `classes_ = ['bug', 'style']`. It has no `clean` class at all, so it cannot label the 401 clean test samples correctly. The dataset was regenerated with a different label scheme five days after that model was trained and it was never retrained.
>
> I'd also flag that these numbers come from synthetically injected bugs, so they measure pattern recognition on a known generator, not real-world bug detection. That's why what actually ships is static analysis plus an LLM, and why the next piece of work is a hand-labelled evaluation set."

### Q2: What types of bugs can it detect?

**Answer:**
> "We focused on common, detectable patterns:
> - **Python**: Off-by-one errors, boundary condition mistakes, loose comparisons
> - **JavaScript**: Loose equality (== vs ===), negated conditions, undefined variables
> 
> We didn't try to detect all bugs—that's unsolvable in the general case. Our focus is on patterns that are both common and detectable from code structure."

### Q3: Why synthetic bugs?

**Answer:**
> "Real-world bugs are rare and hard to label. Synthetic bugs let us:
> 1. Create controlled, known bugs
> 2. Generate a large balanced dataset
> 3. Avoid spending months manually labeling real bugs
> 
> It's a practical trade-off. We verify the patterns are realistic."

### Q4: Can I add more languages?

**Answer:**
> "Yes! The pipeline is language-agnostic:
> 1. Download code for the new language
> 2. Create synthetic bugs (language-specific patterns)
> 3. Build dataset
> 4. Train models
> 
> The main work is step 2—defining what bugs look like in that language."

### Q5: Why two models (baseline + transformer)?

**Answer:**
> "Different use cases:
> - **Baseline**: Production deployment, no GPU needed, 50ms latency, interpretable
> - **Transformer**: Research, higher accuracy, better explanations, slower
> 
> This flexibility lets you choose speed vs accuracy."

### Q6: How do decision thresholds work?

**Answer:**
> "By default, the model predicts 'bug' if confidence > 50%. But the optimal threshold might be 65% or 35% depending on your use case.
> 
> We use the validation set to find the threshold that maximizes F1-score for each class. This is training-free optimization—we don't touch the test set."

### Q7: Can I use this in production?

**Answer:**
> "Absolutely! The backend is a FastAPI service that can be:
> - Deployed to Docker
> - Run locally (no cloud)
> - Integrated with CI/CD pipelines
> - Called from any application
> 
> The baseline model is production-ready. The transformer is optional."

### Q8: What's the difference between bug, style, and clean?

**Answer:**
> - **Bug**: Logic errors, boundary mistakes, unsafe operations (HIGH severity)
> - **Style**: Code quality, naming, unused variables (LOW-MED severity)
> - **Clean**: Well-written code, no issues (LOW severity)
> 
> The model is trained to distinguish these three categories."

---

## Presentation Outline (15-20 minutes total)

| Section | Time | Content |
|---------|------|---------|
| **Introduction** | 1-2 min | Problem statement + solution |
| **Architecture** | 2-3 min | 3-layer system overview |
| **Dataset** | 2-3 min | Data pipeline, balancing, train/val/test |
| **Models** | 2-3 min | Baseline vs Transformer, training process |
| **Live Demo** | 3-5 min | Show UI, test 3-4 code examples |
| **Results** | 1-2 min | Dataset size, inference speed, F1-scores |
| **Q&A** | 2-3 min | Answer questions |
| **Total** | 15-20 min | Complete presentation |

---

## Pro Tips

1. **Start with demo first** if you're short on time
2. **Use real code examples** they can relate to
3. **Emphasize explainability** (not just predictions)
4. **Show the full pipeline** to demonstrate ML systems knowledge
5. **Be honest about limitations** (what it can't detect)
6. **Highlight the engineering** (not just ML theory)
7. **Mention future work** (more languages, more bug types)

---

## Talking Points to Emphasize

✅ **End-to-end ML system**: Data → Models → API → Frontend  
✅ **Production-ready**: Docker-deployable, no external dependencies  
✅ **Explainable**: Not a black box, provides reasons for findings  
✅ **Flexible**: Swap models (baseline ↔ transformer)  
✅ **Balanced dataset**: Proper train/val/test split  
✅ **Multi-language**: Python and JavaScript support  
✅ **Type-safe**: TypeScript frontend, Python type hints  
✅ **Scalable**: Modular architecture supports adding languages/models

---
