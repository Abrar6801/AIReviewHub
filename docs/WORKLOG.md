# P0 Hardening — Work Log

Branch: `chore/p0-hardening`  ·  Base: `main` @ `4f47494`  ·  Date: 2026-08-19

A running record of every decision made while executing the P0 action row, and
how each error encountered was diagnosed and resolved. Written as the work
happened, not reconstructed afterward.

---

## Decisions taken before any code changed

### D1 — Work on a branch, not on `main`

**Decision:** create `chore/p0-hardening` and push it as a branch rather than
committing to `main`.

**Why:** `main` is the default branch of a public repo. These changes include
deletions and behavioural changes to the request path; they should be reviewable
as a unit and revertable with a single `git revert` of a merge, rather than
interleaved into `main`'s history.

### D2 — Do not commit `AIReviewHub_AUDIT.md`

**Decision:** add it to `.gitignore`.

**Why:** it is a candid internal document that enumerates unverifiable resume
claims. A public reader encounters the critique without the context that the
issues were subsequently fixed. It remains useful locally as the source of
record for what was measured.

### D3 — Normalize line endings before committing anything else

**Decision:** add `.gitattributes` with `* text=auto` and run
`git add --renormalize .` as the first commit on the branch.

**Why — this was a real finding, not housekeeping.** `git status` reported 29
modified files. `git diff --stat` showed `PRESENTATION_GUIDE.md` at 986 changed
lines and `README.md` at 768 — larger than the files themselves. Diffing with
`--ignore-all-space` reduced the set to **10 files with real changes**. Cause
confirmed with `file`:

```
README.md              HEAD_CRLF=0  WORKTREE_CRLF=1
PRESENTATION_GUIDE.md  HEAD_CRLF=0  WORKTREE_CRLF=1
model/service/main.py  HEAD_CRLF=0  WORKTREE_CRLF=0
```

Editing on Windows had rewritten most text files as CRLF while `main.py` (edited
through a different tool) stayed LF. Committing without normalizing would have
buried ~1,900 lines of real work under ~2,300 lines of invisible whitespace
churn, and made every future `git blame` useless.

After renormalizing, `README.md` and eight scripts dropped out of the staged set
entirely — proof their diffs were 100% line-ending noise.

PowerShell files are pinned to `eol=crlf`; binary model artifacts are marked
`binary` so git never attempts text conversion on them.

---

## Errors encountered

### E1 — `fatal: empty ident name` on the first commit

**Symptom:**

```
Author identity unknown
fatal: empty ident name (for <moham@AbrarsAlienware.localdomain>) not allowed
```

**Diagnosis:** no `user.name` / `user.email` configured in this environment. The
existing history was authored elsewhere, so the repo had never needed a local
identity.

**Resolution:** read the existing history to avoid inventing an identity —

```
git shortlog -sne --all  →  Abrar6801 <mohammedabrarullah682001@gmail.com>
```

Set that identity **repo-local** (no `--global`), so the branch's commits match
the existing authorship and no machine-wide config is altered.

---

## P0 items, as executed

### P0-1 — Commit tests, CI, Docker and deploy configs

Committed `tests/`, `.github/`, `Dockerfile`, `docker-compose.yml`,
`render.yaml`, `vercel.json`, `requirements-dev.txt`, `.flake8`. All were
untracked, so a fresh clone contained no tests, no CI and no deploy config.

**Decision:** commit these separately from the outstanding source changes.
Mixing them would have hidden a ten-file infrastructure addition inside a
1,400-line source diff.

### P0-5 — Remove demo-specific rules

Deleted two rules from `rule_classify`:

```python
p = re.compile(r"\btotal\s*\+=\s*value\b")            # matches one demo snippet
p = re.compile(r"function\s+firstPositive")           # matches one function name
```

**Verified safe before deleting:** `grep` across `tests/` and `scripts/` found
only `tests/test_api.py:142`, which uses `total += arr[i]` — that does not match
`total += value`, and the JS tests depend on the `<= .length` and loose-equality
rules instead. Suite stayed green.

### P0-3 — Rate limiter correctness

Four defects, all in the same area:

1. **Proxy address used as the client identity.** `request.client.host` is the
   reverse proxy for every request once deployed behind Render, so all callers
   shared one bucket.
2. **Naively trusting `X-Forwarded-For` would have replaced that with a worse
   bug.** The header is caller-supplied. Added `AIREVIEWHUB_TRUST_PROXY`
   (default **off**) and read the Nth entry **from the right**, since proxies
   append the peer they observed — so a spoofed prefix is pushed left and
   discarded. `render.yaml` enables it for the one deployment that sits behind
   a proxy we control.
3. **Unbounded growth.** `_rate_windows` is a `defaultdict(list)` that never
   dropped keys. Added an interval-guarded sweep — sweeping per request would
   be O(addresses) on every call.
4. **Two workers, process-local state.** The Dockerfile ran `--workers 2` while
   the limiter and cache are plain dicts, so 60 rpm was really 120 and cache
   hits were halved.

**Decision: one worker, not Redis.** Adding a stateful dependency to dodge the
constraint costs an outage surface and explains worse than documenting the
limit. The constraint is now recorded in a comment above the table and in the
Dockerfile `CMD`.

**Scope call:** also switched the API-key comparison to `secrets.compare_digest`
and replaced `path.endswith("/health")` with an exact-path set. Both are
two-line security fixes in the function being edited; splitting them into a
separate pass was not worth the churn.

**Tests: 46 → 60.** New coverage for spoofed prefixes, hop counting,
out-of-range hop counts, prune behaviour, and the prune interval guard.

### P0-4 — Split training dependencies out of serving

`requirements.txt` went from 17 packages to 9. `torch` (~700 MB) was being
installed into a 512 MB Render plan for a code path that never imports it.

**Verification approach:** the test venv was built with *exactly* the proposed
serving set — no torch, transformers, pandas, datasets or tqdm — **before** the
split was written. The full suite passing on that set is direct evidence the
split is safe, rather than an assumption checked afterwards. A live review
request was also run with transformers absent and returned findings normally.

### P0-2 — Replace unbacked accuracy claims

Six claim sites in `PRESENTATION_GUIDE.md` carried hedged ranges (`~85-90%`,
`~90-95%`) with no artifact. Replaced with measured macro-F1 and added a "Why
the models were benched" section documenting the pivot, the `classes_` mismatch
in the Python model, the W292 root cause of the missing `clean` class, and the
three-string explainer corpus.

**Decision:** rewrite rather than delete. Deleting leaves a gap where a reader
expects results; the measured numbers plus the reason they are what they are is
a stronger document than either the inflated claim or silence.

---

## Errors encountered (continued)

### E2 — `git status --cached` is not a valid option

**Symptom:** `error: unknown option 'cached'`, aborting the `&&` chain before
the commit ran.

**Diagnosis:** `--cached` belongs to `git diff` and `git rm`, not `git status`.

**Resolution:** used `git diff --cached --name-status`. The preceding `git add`
had already succeeded, so no state needed unwinding — only the command was
re-issued.

### E3 — CI would have failed on its first ever run

**Symptom:** running the exact CI lint command locally gave `exit=1` with **31
violations**.

**Why it had gone unnoticed:** `.github/workflows/ci.yml` was untracked, so the
pipeline had never executed once. Committing it in P0-1 would have produced a
red badge on the first push.

**Diagnosis:** all 31 violations were pre-existing; none came from the P0 edits.
Confirmed by diffing the reported lines against `HEAD`.

**Resolution — fixed properly where possible, suppressed only where not:**

| Violation | Fix |
|---|---|
| `E402` ×5 in `main.py` | Moved `load_dotenv()` *below* the import block. It only needs to run before the module-level `os.environ` reads further down, so this is a real fix, not a suppression. |
| `E501` ×2 in `main.py` | Wrapped a list comprehension and an inline conditional across several lines. |
| `F841` in `make_dataset_json1.py` | `n_test` was assigned and never used; the slice below computes the bound directly. Removed. |
| 23 style violations in legacy `scripts/` | Added `per-file-ignores` entries, matching the rationale already present in `.flake8` for the legacy training scripts. |

`flake8` now exits 0 on the exact command CI runs.

### E4 — Work log swept into an unrelated commit

**Symptom:** `git add -A` for the source-changes commit also staged
`docs/P0_WORKLOG.md`.

**Assessment:** cosmetic. The file's content is correct and history rewriting on
a branch about to be pushed carries more risk than the tidier history is worth.
Left as-is; subsequent updates are committed separately.

---

## Verification

| Gate | Before | After |
|---|---|---|
| `pytest tests/` | 46 passed | **60 passed** |
| `flake8 model/ scripts/` (exact CI command) | **exit 1**, 31 violations | **exit 0** |
| Serving dependency count | 17 | **9** |
| Live review request without torch installed | — | 200, findings returned |

## Not done — deferred to P1

- The rules engine still returns at most one finding per file; every branch of
  `rule_classify` ends in `return`. Confirmed again during the smoke test: a
  snippet with both an off-by-one *and* a mutable default argument reported only
  the off-by-one.
- `_resolve_eslint()` picked `eslint.cmd` when run under WSL, which would not
  execute on Linux. Environment-specific and not triggered in the Docker image,
  but worth a platform guard.
- Cached responses still replay the original `latency_ms`.
- `category` in the frontend zod schema still lacks the `.catch()` that
  `severity` has.

---
---

# P1 + P2 Implementation — Work Log

Branch: `chore/p1-implementation` (stacked on `chore/p0-hardening`)

## Decisions taken up front

Four questions were answered before starting, because each changed the work:

| Question | Chosen | Consequence |
|---|---|---|
| How to build the eval set | Mine real repos via GitHub API | 164 real functions with per-row provenance |
| Live Groq calls | Mock only | No quota used, no code sent externally; injection defenses fully testable with a stub |
| Ruff vs pylint | Replace pylint | ~34x faster analysis; some pylint-only checks lost |
| Licence | MIT | `LICENSE` + `NOTICE.md` propagating third-party terms |

## The result that mattered most

The golden eval set justified itself on its first run. Measuring the pipeline
that actually serves requests showed **80.5% of working library code drew a
bug-severity finding**. The cause was the same class of failure that destroyed
the `clean` label during dataset construction: analysers that assume a whole
module, applied to function-level extracts.

Fixing it took ~40 lines. The measurement to find it took the whole harness.
That asymmetry is the argument for building the harness.

    false positive rate   80.5%  ->  4.9%
    detection rate       100.0%  -> 100.0%   (unchanged — the fix was narrow)
    line accuracy         90.0%  ->  90.0%

## Errors encountered (continued)

### E5 — Suppressing rules on tool *resolution* rather than tool *success*

**Symptom:** `test_loose_equality_returns_bug` failed after the rule registry
landed.

**Diagnosis:** the new supersession logic marked ESLint "available" because
`_resolve_eslint()` returned a path. Under WSL that path was the Windows `.cmd`
shim, which fails at exec time with `Exec format error`. So ESLint contributed
nothing *and* suppressed the fallback rule — a broken analyser silently removed
coverage instead of degrading to it.

**Resolution:** `run_ruff` and `run_eslint` now return `None` for "did not run",
distinct from `[]` for "ran, found nothing". Availability means a report was
produced. Also guarded the `.cmd` shim behind `sys.platform == "win32"`.

This was the most valuable test failure of the session: the bug inverted the
graceful-degradation property the fallback exists to provide.

### E6 — ESLint 85x slower under WSL

**Symptom:** `test_latency_is_reasonable` failed; ESLint took 5.87 s per call.

**Diagnosis:** measured to isolate the cause rather than loosening the
assertion — `node -e '0'` runs in 0.037 s, the same ESLint copied to a native
Linux path runs in 0.072 s, and from `/mnt/c` it takes 6.13 s. It is WSL's 9P
filesystem crossing the Windows boundary, not ESLint and not the code change.

**Resolution:** added `AIREVIEWHUB_ESLINT_PATH`, a legitimate deployment knob
that also makes the slow path avoidable when testing. The assertion was left
untouched.

### E7 — An incomplete `cp -r` produced a misleading green test run

**Symptom:** the suite passed "with ESLint working", but ESLint was actually
erroring with `Cannot find module '@eslint/eslintrc'`.

**Diagnosis:** the earlier `cp -r` of `node_modules` had exited non-zero and
copied only part of the tree. The tests still passed because the fallback rules
covered the assertions — a real pass, but not the one being claimed.

**Resolution:** re-copied via `tar`, verified `eslint --version`, and re-ran.
With ESLint genuinely running, the measured false-positive rate was *worse*
(80.5% vs 59%), because ESLint's `no-undef` has the same fragment problem as
pyflakes. The corrected environment produced the finding.

### E8 — The new CI gate failed in CI's own configuration

**Symptom:** the eval gate passed locally and would have failed on GitHub.

**Diagnosis:** CI's Python job installs no Node, so ESLint never resolves.
Measured in that configuration: JavaScript detection **30%**, overall 65%,
below the 85% floor.

**Assessment — this is a product finding, not a CI quirk.** JavaScript coverage
depends on ESLint far more than Python's depends on ruff: pyflakes runs
in-process and cannot go missing, so Python detection is 100% either way.

**Resolution:** CI now installs Node before the eval step, so the gate measures
the configuration the Docker image ships. Recorded as D11 in `docs/DECISIONS.md`
with the numbers, and an open item proposing oxlint to remove the Node
dependency the way ruff removed the pylint subprocess.

### E9 — Two wrong symbol names in one edit

**Symptom:** `transformer_train.py` referenced `DATASETS` and `load_jsonl`,
neither of which exists in that module (`DATASETS_DIR`, and no such helper).

**Resolution:** caught by `py_compile` and a targeted grep of the module's own
constants before running anything. Replaced with an inline read of the split.
Cheap because it was checked immediately rather than at the end.

### E10 — Working directory leaked between commands

**Symptom:** a `cd frontend` persisted, so a later verification ran flake8 and
pytest against paths that did not exist; both reported nothing while the commit
proceeded.

**Resolution:** re-ran the gates from the repo root — they were green, so the
commit stood. Subsequent commands use absolute paths.

## Verification

| Gate | P0 end | P1/P2 end |
|---|---|---|
| `pytest tests/` | 60 | **110** |
| `flake8 model/ scripts/ evals/ tests/` | exit 0 (2 dirs) | **exit 0 (4 dirs)** |
| Pipeline false positive rate | not measured | **4.9%** |
| Pipeline detection rate | not measured | **100%** |
| Review latency, sample snippet | 698 ms | **56 ms** |
| Serving dependencies | 9 | 9 (pylint swapped for ruff) |
| train/test overlap | 33 | **0** |

## Environment caveats, for anyone reproducing

- ESLint from `/mnt/c` under WSL is ~85x slower than on a native Linux path.
  Set `AIREVIEWHUB_ESLINT_PATH` to a copy on the Linux filesystem.
- `frontend/npm run build` fails under WSL because `node_modules` was installed
  on Windows and contains only `@rollup/rollup-win32-*` binaries. `tsc -b` and
  `eslint` both pass; CI's `npm ci` on Linux installs the correct binary.

---
---

# PR Review — Work Log

Branch: `feat/pr-review` (stacked on `chore/p1-implementation`)

Goal: move the analysis from a paste box to the place review actually happens.

## Structure

    model/review/diff.py   unified diff parsing, line/position mapping, scoping
    model/review/pr.py     GitHub client, comment construction, CLI
    .github/workflows/pr-review.yml

`analyze_code()` was extracted into `model/service/main.py` first. The service
and the eval harness already had near-identical copies of the analysis stage and
the reviewer would have been a third; all three now call one function.

## Decisions

**Analyse whole files, scope afterwards.** The alternative — analysing hunks —
would have walked straight back into D6: a hunk is a fragment, and fragments are
what produced the 80% false positive rate. Fetching full file contents costs one
API call per changed file and makes the analysers behave as designed.

**Parser tests run against real `git diff` output.** Hand-written fixtures omit
what actually breaks parsers. The generated cases caught renames, `/dev/null`
sides, multi-hunk files and `\\ No newline at end of file`.

**`pull_request`, not `pull_request_target`.** The latter combines a write token
with checked-out PR code. ESLint is installed pinned from the registry rather
than the PR's `package.json`, so a pull request cannot inject install scripts.

## Errors encountered (continued)

### E11 — A mangled expression left in `format_comment`

**Symptom:** a line reading
`f"..." + (f" · `{rule}`" for _ in [0]).__next__() if False else (...)`.

**Assessment:** leftover from a botched edit. It evaluated correctly — the
`if False` selected the sane branch — so no test would have caught it, and it
would have been indefensible in review.

**Resolution:** replaced with the one-line conditional it was trying to be.
Worth recording because "the tests pass" did not make it acceptable.

### E12 — JSON-decoding a non-JSON media type

**Symptom:** `json.decoder.JSONDecodeError: Extra data: line 1 column 3` on the
first dry run against a real pull request.

**Diagnosis:** `_request` special-cased `application/vnd.github.v3.diff` for raw
text but not `application/vnd.github.raw`, which file contents use, so raw
Python source was handed to `json.loads`.

**Why the stubs missed it:** every unit test injects a fake client, so the HTTP
layer was never exercised. This is the class of bug only a real call finds.

**Resolution:** return text for any media type that is not
`application/vnd.github+json`, rather than enumerating the raw ones.

### E13 — The tool's first review of its own pull request was mostly wrong

**Symptom:** six comments on PR #2; five were false positives.

**Diagnosis, two independent causes.**

1. Rules are regexes over raw text, so they matched inside string literals. The
   worst case flagged `main.py:358` for an off-by-one — that line *is* the rule's
   own regex pattern, written as a string.
2. `tests/` was reviewed as production code. Those files contain deliberately
   broken snippets as fixtures.

**Resolution:** `_mask_literals()` blanks string and comment content before the
regex layer runs, one character for one so line and column numbers are
untouched; `SKIP_PATTERNS` excludes test, vendor and generated paths in the
reviewer only.

The masking created a genuine tension, caught by an existing test:
`js-typeof-object-null` exists to inspect a quoted type name and stopped
matching. Resolved with a per-rule `needs_literals` opt-out, plus a test
asserting exactly one rule uses it — so adding another is a deliberate act.

**Result: 6 comments to 2**, both genuine. Corpus metrics were unchanged at 4.9%,
which says the corpus contains no string-literal or fixture cases. Recorded as an
open item: extracted functions under-represent real repository content.

## Verification

| Gate | before | after |
|---|---|---|
| `pytest tests/` | 110 | **176** |
| `flake8` (4 dirs) | exit 0 | exit 0 |
| Pipeline false positive rate | 4.9% | 4.9% (unchanged) |
| Detection rate | 100% | 100% |
| Comments on this repo's own PR #2 | 6 (5 wrong) | **2 (both genuine)** |
