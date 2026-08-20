# Decision record

Why this system is built the way it is, including the parts that did not work.
Each entry states the decision, the evidence behind it, and what it cost.

---

## D1 — The shipped reviewer is static analysis plus an LLM, not a trained model

**Decision.** `AIREVIEWHUB_BACKEND` defaults to `static`. Requests are served by
deterministic rules, pyflakes, ruff and ESLint, with a single batched Groq call
turning raw findings into one sentence each. The fine-tuned transformers are not
in the request path.

**Evidence.** Measured on the held-out test split:

| Model | Python | JavaScript |
|---|---|---|
| TF-IDF + LogisticRegression | 0.229 macro-F1 | **0.911 macro-F1** |
| Fine-tuned transformer | 0.426 macro-F1 | 0.573 macro-F1 |

On JavaScript the TF-IDF baseline beat fine-tuned GraphCodeBERT — 0.911 against
0.860 when both are scored over the two classes that exist. A 125M-parameter
encoder requiring ~500-2000 ms per inference lost to a linear model requiring
~50 ms.

**Cost.** The transformer work does not appear in the product. That is the
correct outcome of an experiment that answered its question, and it is recorded
here rather than disguised.

---

## D2 — The Python baseline is broken, and the cause is a missing newline

**What happened.** `models/python/clf.pkl` has `classes_ = ['bug', 'style']`.
There is no `clean` class, so it cannot correctly label any of the 401 clean
test samples. Hence 0.229 macro-F1.

**Root cause, traced end to end.** `download_hf_dataset.py` wrote each file with
`f.write(code)` and no trailing newline. flake8 emitted **W292 "no newline at
end of file" exactly 9,998 times — once per file**. The labeller in
`make_dataset_json1.py` marks a file `style` if it has *any* finding and `clean`
otherwise. Every Python file therefore became `style`, and the `clean` class
ceased to exist.

The dataset was later regenerated under a different scheme; the Python model was
never retrained against it. The JavaScript model survived only because its
`['bug', 'clean']` schema still matched.

**Consequence.** A one-byte file-writing detail destroyed a label class, which
produced a degenerate model, which produced a metric that looks like a modelling
failure and is actually a data-pipeline failure.

---

## D3 — The `style` class was a phantom in every metric

Zero `style` rows exist in any split, yet `style` was hardcoded in
`eval_transformer.py`, in `transformer_train.py`, in both `hf-cls/config.json`
files, and in the frontend enum. Every three-class macro-F1 was therefore
averaged over a class with no support, which contributed a guaranteed 0.0.

The JavaScript transformer's 0.573 is 0.860 when scored over the classes that
exist.

**Decision.** Label sets are derived from the data at training time and narrowed
to observed classes at evaluation time. `style` stays in the *API* contract,
because the static analysers genuinely emit it at runtime; it is gone from the
ML label lists, where it never had any examples.

---

## D4 — The CodeT5 explainer was killed by its labels, not its architecture

`transformer_train_explainer.py` builds targets from the `explanations` field.
That field contains **three distinct strings across the entire corpus** (6,637
empty, 3,307 identical, 3,278 identical). A seq2seq model given three targets
can only produce three sentences.

**Decision.** Generate explanations with an LLM at request time. This is a
labelling failure, not a tuning failure, and no amount of training would have
fixed it.

---

## D5 — Synthetic bug injection is adequate for training and not for evaluation

Training bugs come from `scripts/inject_bugs_*.py`, eight regex transforms with
a fixed seed. The problem is that the transforms leave fingerprints. The
swallowed-exception transform emits the literal string:

```
"except:\n        pass\n        #"
```

A fixed eight-space indent and a trailing `#`. A character n-gram model does not
learn "swallowed exception"; it learns that string. This very likely inflates
the JavaScript baseline's 0.911.

**Decision.** Keep the synthetic set for training, and evaluate on something
else. `evals/` mines real functions from ten permissively-licensed libraries and
pairs them with 20 defect cases written by hand, one at a time.

---

## D6 — Precision is the product, and it was never measured

Every eval in this repo scored a classifier that is not in the request path.
`evals/run_pipeline_eval.py` was the first measurement of the analysis that
actually serves requests. It found:

> **80.5% of working library code drew at least one bug-severity finding.**
> 132 of 164 functions. Python 91.2%, JavaScript 62.9%.

**Cause.** Users paste single functions. pyflakes and ESLint assume a complete
module, so every reference to a module-level import became `undefined name` or
`no-undef` at HIGH severity. 99 of 102 Python snippets contained no import
statement of their own.

This is the *same class of failure as D2*: tooling that assumes whole modules,
applied to function-level extracts.

**Decision.** `_is_fragment()` treats a snippet with no imports as an excerpt.
Unresolved names there are reported as low-confidence style notes reading "may
be defined outside this snippet" rather than as bugs. A snippet that *does*
import is treated as self-contained, where an unresolved name is likely a real
typo and is still a bug.

| | before | after |
|---|---|---|
| false positive rate | 80.5% | **4.9%** |
| detection rate | 100.0% | 100.0% |
| line accuracy | 90.0% | 90.0% |

Both runs are committed under `results/`.

---

## D7 — ruff replaces pylint

pylint booted a Python interpreter and its plugin chain on every request.
Measured on the same snippet: **pylint 0.55 s, ruff 0.016 s**. ruff reads from
stdin, so the temp file and its cleanup are gone. End-to-end review latency on
a sample snippet fell from 698 ms to 56 ms.

**Cost.** Some pylint-only checks are no longer available. The C and R
categories were already disabled as too noisy for snippets, so the practical
loss is small.

---

## D8 — Rules stand down when an analyser covers them, but never disappear

The rule layer previously returned on its first match, so a file with two
defects reported one. It is now a registry that yields every match.

Each rule may name an analyser that supersedes it. The subtlety is that
"available" must mean *actually produced a report*, not *resolved on disk*: an
analyser that resolves but fails at runtime must not suppress the fallback, or a
broken tool silently removes coverage instead of degrading to it. `run_ruff` and
`run_eslint` return `None` for "did not run", distinct from `[]` for "ran, found
nothing".

---

## D9 — One uvicorn worker, not Redis

The response cache and the rate-limit table are process-local dicts. The
Dockerfile previously started two workers, so the advertised 60 rpm was really
120 and the cache hit rate was halved.

**Decision.** Run one worker and document the constraint. Adding Redis to a
project deployed on a free tier buys an outage surface to avoid explaining a
limitation that is more impressive stated than hidden. Horizontal scaling
requires shared state; that is a known, recorded trade-off rather than an
oversight.

---

## D10 — The reviewed snippet is untrusted input to the LLM

User code was interpolated into the prompt inside a plain ` ```lang ` fence,
which submitted code can close before writing its own instructions.

**Decision.** Fence the snippet with a per-request nonce the submitter cannot
predict; state in the system prompt that fenced content is data to describe and
never instructions to follow; and shape-check every returned explanation —
first line only, length-capped, discarded if it echoes the fence. A successful
injection can at worst yield one wrong sentence. It cannot restructure the
response or leak the scaffolding.

---

## D11 — JavaScript coverage depends on ESLint far more than Python's does on ruff

Found while wiring the evaluation gate into CI. The Python job had no Node
installed, so ESLint never resolved, and the gate failed:

| Configuration | JS detection | Overall detection |
|---|---|---|
| ESLint present | 100% | 100% |
| ESLint absent (rules only) | **30%** | 65% |

The fallback rules catch 3 of 10 JavaScript defect cases. They cover off-by-one,
assignment-in-condition and float equality; they do not cover duplicate keys,
duplicate switch cases, `NaN` comparison, invalid `typeof` strings, unreachable
code, or self-comparison — all of which ESLint checks.

Python degrades far better: pyflakes runs in-process and cannot go missing, so
Python detection stays at 100% either way.

**Decision.** CI installs Node before the evaluation step, so the gate measures
the configuration the Docker image actually ships. Degrading to rules-only is a
real fallback for availability, but it is not equivalent coverage, and the
numbers now say so explicitly rather than implying the rules are a substitute.

---

## Still open

- **Detection rate is measured against 20 hand-written defects.** 100% on that
  set is a floor, not a headline. The set needs to grow and to include subtler
  defects.
- **The `clean` rows are labelled by provenance, not exhaustive audit.** The
  assumption that a released function in `requests` or `lodash` contains no
  outright bug is documented, not verified line by line.
- **Explanation quality is unmeasured.** Findings are scored; the sentences
  attached to them are not. That needs an LLM judge calibrated against a human
  sample, with agreement reported.
- **The Python baseline model has still not been retrained** against the current
  label scheme. Until it is, `AIREVIEWHUB_BACKEND=baseline` is unusable for
  Python.
- **JavaScript has no in-process analyser.** ESLint is a Node subprocess, so a
  deployment without Node loses 70% of JavaScript detection (D11). A Rust-based
  linter such as oxlint would remove the Node dependency the way ruff removed
  the pylint subprocess.
