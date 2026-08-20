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
