"""Review a pull request and post findings as inline comments.

Design notes worth knowing before changing anything here.

**Analysis runs on the full post-change file, not on the diff.** A diff hunk is
a fragment: its imports and sibling definitions are missing, which is exactly
the condition that made the analysers report 80% of working code as buggy (see
docs/DECISIONS.md D6). Fetching the whole file restores that context, so the
analysers behave as designed. Narrowing to changed lines happens afterwards, in
scope_to_diff. Context for accuracy, diff scope for relevance.

**One review, not N comments.** Posting comments individually produces N
notifications and reads as spam. The GitHub reviews API accepts a batch, so a
run leaves exactly one review no matter how many findings it carries.

**Reruns update rather than accumulate.** Every comment carries a hidden marker;
before posting, comments from previous runs of this tool are resolved by
comparing markers, so pushing three times to a branch does not triple the
comments.
"""
from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Dict, List, Optional

from model.review.diff import FileDiff, changed_files, scope_to_diff

API_ROOT = os.environ.get("GITHUB_API_URL", "https://api.github.com")

#: Hidden HTML comment so the tool can recognise its own comments on a rerun.
MARKER = "<!-- aireviewhub -->"

#: Only these are worth interrupting an author for. Style notes are summarised
#: in the review body instead of becoming inline comments.
COMMENTABLE_CATEGORIES = {"bug"}

#: Paths not worth reviewing. Test files deliberately contain broken code as
#: fixtures — commenting on a fixture that exists to exercise a rule is pure
#: noise, and it is what this tool did on its own first pull request.
SKIP_PATTERNS = (
    re.compile(r"(^|/)tests?/"),
    re.compile(r"(^|/)test_[^/]*\.py$"),
    re.compile(r"[^/]*_test\.py$"),
    re.compile(r"\.(test|spec)\.[jt]sx?$"),
    re.compile(r"(^|/)(node_modules|vendor|dist|build|\.venv)/"),
    re.compile(r"(^|/)(migrations|__snapshots__|fixtures)/"),
    re.compile(r"\.min\.js$"),
)


def should_skip(path: str) -> bool:
    return any(p.search(path) for p in SKIP_PATTERNS)


SEVERITY_LABEL = {"HIGH": "🔴 High", "MED": "🟠 Medium", "LOW": "🔵 Low"}


class GitHubError(RuntimeError):
    pass


class GitHub:
    """The slice of the REST API this tool needs."""

    def __init__(self, token: str, repo: str):
        if not token:
            raise GitHubError("no GitHub token; set GITHUB_TOKEN")
        self.token = token
        self.repo = repo

    def _request(self, method: str, path: str, body=None, accept="application/vnd.github+json"):
        url = path if path.startswith("http") else f"{API_ROOT}{path}"
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.token}")
        req.add_header("Accept", accept)
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", "aireviewhub")
        if data:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                # Only the JSON media type is JSON. The diff and raw-content
                # types return text, and decoding those as JSON fails on the
                # first non-JSON byte.
                if accept != "application/vnd.github+json":
                    return raw.decode("utf-8", errors="replace")
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")[:500]
            raise GitHubError(f"{method} {url} -> {exc.code}: {detail}") from exc

    def pull_diff(self, number: int) -> str:
        return self._request("GET", f"/repos/{self.repo}/pulls/{number}",
                             accept="application/vnd.github.v3.diff")

    def pull(self, number: int) -> dict:
        return self._request("GET", f"/repos/{self.repo}/pulls/{number}")

    def file_content(self, path: str, ref: str) -> Optional[str]:
        quoted = urllib.parse.quote(path)
        try:
            raw = self._request(
                "GET", f"/repos/{self.repo}/contents/{quoted}?ref={ref}",
                accept="application/vnd.github.raw",
            )
        except GitHubError:
            return None
        return raw if isinstance(raw, str) else None

    def existing_review_comments(self, number: int) -> List[dict]:
        out, page = [], 1
        while True:
            batch = self._request(
                "GET", f"/repos/{self.repo}/pulls/{number}/comments?per_page=100&page={page}")
            if not batch:
                break
            out.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return out

    def delete_comment(self, comment_id: int) -> None:
        self._request("DELETE", f"/repos/{self.repo}/pulls/comments/{comment_id}")

    def create_review(self, number: int, commit_id: str, body: str, comments: List[dict]) -> dict:
        return self._request("POST", f"/repos/{self.repo}/pulls/{number}/reviews", {
            "commit_id": commit_id,
            "body": body,
            # COMMENT, never REQUEST_CHANGES: a static analyser should inform a
            # human reviewer, not block a merge on its own judgement.
            "event": "COMMENT",
            "comments": comments,
        })


def _fetch_content(gh: Optional[GitHub], file_diff: FileDiff, ref: str,
                   local_root: Optional[str]) -> Optional[str]:
    """Full post-change contents of a file, from disk if available, else the API."""
    if local_root:
        candidate = os.path.join(local_root, file_diff.path)
        if os.path.isfile(candidate):
            with open(candidate, encoding="utf-8", errors="replace") as fh:
                return fh.read()
    if gh is not None:
        return gh.file_content(file_diff.path, ref)
    return None


def build_comments(diff_text: str, ref: str, gh: Optional[GitHub] = None,
                   local_root: Optional[str] = None, analyzer=None) -> Dict[str, list]:
    """Analyse every reviewable file in the diff and scope findings to it.

    Returns {"comments": [...], "skipped": [...], "style": [...]}.
    `analyzer` is injectable so tests do not need the real toolchain.
    """
    if analyzer is None:
        from model.service.main import analyze_code as analyzer  # local: heavy import

    comments: List[dict] = []
    style: List[dict] = []
    skipped: List[str] = []

    for file_diff in changed_files(diff_text):
        if should_skip(file_diff.path):
            skipped.append(f"{file_diff.path} (test or generated path)")
            continue
        content = _fetch_content(gh, file_diff, ref, local_root)
        if content is None:
            skipped.append(f"{file_diff.path} (contents unavailable)")
            continue

        findings = analyzer(content, file_diff.lang)
        for finding in scope_to_diff(findings, file_diff):
            if finding.get("category") in COMMENTABLE_CATEGORIES:
                comments.append(finding)
            else:
                style.append(finding)

    return {"comments": comments, "style": style, "skipped": skipped}


def format_comment(finding: dict) -> str:
    severity = SEVERITY_LABEL.get(finding.get("severity", "MED"), finding.get("severity", ""))
    tool = finding.get("tool", "analysis")
    rule = finding.get("rule_id")
    attribution = f"`{tool}` · `{rule}`" if rule else f"`{tool}`"
    return (
        f"{MARKER}\n"
        f"**{severity}** — {finding.get('message', '').strip()}\n\n"
        f"<sub>{attribution}</sub>"
    )


def format_body(result: dict, reviewed_files: int) -> str:
    n = len(result["comments"])
    lines = [MARKER, "## AIReviewHub", ""]
    if n:
        lines.append(f"**{n} issue{'s' if n != 1 else ''}** on lines changed in this pull request.")
    else:
        lines.append("No issues found on the lines changed in this pull request.")
    lines.append("")
    lines.append(f"<sub>Reviewed {reviewed_files} file(s). "
                 f"Only changed lines are commented on.</sub>")

    if result["style"]:
        lines += ["", "<details><summary>"
                  f"{len(result['style'])} style note(s), not commented inline</summary>", ""]
        for s in result["style"][:20]:
            lines.append(f"- `{s['path']}:{s['line']}` — {s.get('message', '')[:140]}")
        lines.append("</details>")

    if result["skipped"]:
        lines += ["", "<details><summary>"
                  f"{len(result['skipped'])} file(s) skipped</summary>", ""]
        for s in result["skipped"][:20]:
            lines.append(f"- {s}")
        lines.append("</details>")

    return "\n".join(lines)


def to_api_comments(findings: List[dict]) -> List[dict]:
    """Shape findings for the reviews API, using line/side rather than position."""
    out = []
    for f in findings:
        entry = {
            "path": f["path"],
            "line": f["line"],
            "side": "RIGHT",
            "body": format_comment(f),
        }
        end = f.get("end_line")
        if end and end > f["line"]:
            entry["start_line"] = f["line"]
            entry["start_side"] = "RIGHT"
            entry["line"] = end
        out.append(entry)
    return out


def clear_previous(gh: GitHub, number: int) -> int:
    """Remove inline comments left by earlier runs, so reruns replace them."""
    removed = 0
    for comment in gh.existing_review_comments(number):
        if MARKER in (comment.get("body") or ""):
            try:
                gh.delete_comment(comment["id"])
                removed += 1
            except GitHubError:
                pass
    return removed


def main(argv=None) -> int:
    import argparse

    ap = argparse.ArgumentParser(description="Review a pull request's changed lines.")
    ap.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY", ""))
    ap.add_argument("--pr", type=int, default=int(os.environ.get("PR_NUMBER") or 0))
    ap.add_argument("--local-root", default=".",
                    help="read file contents from this checkout instead of the API")
    ap.add_argument("--dry-run", action="store_true", help="print, do not post")
    ap.add_argument("--max-comments", type=int, default=25)
    args = ap.parse_args(argv)

    if not args.repo or not args.pr:
        print("need --repo and --pr (or GITHUB_REPOSITORY and PR_NUMBER)", file=sys.stderr)
        return 2

    token = os.environ.get("GITHUB_TOKEN", "")
    gh = GitHub(token, args.repo)

    pull = gh.pull(args.pr)
    head_sha = pull["head"]["sha"]
    diff_text = gh.pull_diff(args.pr)

    reviewable = changed_files(diff_text)
    result = build_comments(diff_text, head_sha, gh=gh, local_root=args.local_root)

    # Worst first, so the cap keeps what matters most.
    order = {"HIGH": 0, "MED": 1, "LOW": 2}
    result["comments"].sort(key=lambda f: (order.get(f.get("severity"), 1), f["path"], f["line"]))
    if len(result["comments"]) > args.max_comments:
        result["comments"] = result["comments"][:args.max_comments]

    body = format_body(result, len(reviewable))
    api_comments = to_api_comments(result["comments"])

    if args.dry_run:
        print(body)
        for c in api_comments:
            print(f"\n--- {c['path']}:{c['line']}\n{c['body']}")
        return 0

    removed = clear_previous(gh, args.pr)
    gh.create_review(args.pr, head_sha, body, api_comments)
    print(f"posted review: {len(api_comments)} inline comment(s), "
          f"{removed} stale comment(s) removed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
