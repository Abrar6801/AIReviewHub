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

