"""Tests for the pull request reviewer.

No network: the GitHub client and the analyser are both injected. What is being
tested is the review logic — which findings become comments, how reruns behave,
and the shape sent to the reviews API.
"""
import textwrap

import pytest

from model.review import pr
from model.review.pr import (
    MARKER, build_comments, clear_previous, format_body, format_comment,
    to_api_comments,
)

DIFF = textwrap.dedent("""\
    diff --git a/app.py b/app.py
    index 1111111..2222222 100644
    --- a/app.py
    +++ b/app.py
    @@ -1,4 +1,6 @@
     import os
    -x = 1
    +def handler(items=[]):
    +    return items
     z = 4
     w = 5
    diff --git a/README.md b/README.md
    index 3333333..4444444 100644
    --- a/README.md
    +++ b/README.md
    @@ -1 +1 @@
    -old
    +new
    """)

FULL_FILE = "import os\ndef handler(items=[]):\n    return items\nz = 4\nw = 5\n"


class FakeGitHub:
    """Records calls; returns canned data."""

    def __init__(self, contents=None, comments=None):
        self._contents = contents if contents is not None else {"app.py": FULL_FILE}
        self._comments = comments or []
        self.deleted = []
        self.created_review = None

    def file_content(self, path, ref):
        return self._contents.get(path)

    def existing_review_comments(self, number):
        return self._comments

    def delete_comment(self, comment_id):
        self.deleted.append(comment_id)

    def create_review(self, number, commit_id, body, comments):
        self.created_review = {
            "number": number, "commit_id": commit_id,
            "body": body, "comments": comments,
        }
        return {"id": 1}


def analyzer_stub(findings_by_lang):
    def _analyze(code, lang):
        return list(findings_by_lang.get(lang, []))
    return _analyze


# ─── Which findings become comments ─────────────────────────────────────────────

class TestBuildComments:
    def test_finding_on_a_changed_line_becomes_a_comment(self):
        gh = FakeGitHub()
        out = build_comments(DIFF, "sha", gh=gh, analyzer=analyzer_stub({
            "python": [{"line": 2, "message": "mutable default", "category": "bug",
                        "severity": "HIGH", "tool": "ruff", "rule_id": "B006"}],
        }))
        assert len(out["comments"]) == 1
        assert out["comments"][0]["path"] == "app.py"

    def test_finding_on_an_unchanged_line_is_dropped(self):
        """Line 5 exists in the file but the PR did not touch it."""
        gh = FakeGitHub()
        out = build_comments(DIFF, "sha", gh=gh, analyzer=analyzer_stub({
            "python": [{"line": 5, "message": "old problem", "category": "bug"}],
        }))
        assert out["comments"] == []

    def test_style_findings_are_separated_not_commented(self):
        gh = FakeGitHub()
        out = build_comments(DIFF, "sha", gh=gh, analyzer=analyzer_stub({
            "python": [{"line": 2, "message": "naming", "category": "style"}],
        }))
        assert out["comments"] == []
        assert len(out["style"]) == 1

    def test_unsupported_files_are_never_analysed(self):
        seen = []

        def spy(code, lang):
            seen.append(lang)
            return []

        build_comments(DIFF, "sha", gh=FakeGitHub(), analyzer=spy)
        assert seen == ["python"], "README.md must not reach the analyser"

    def test_missing_file_contents_is_reported_not_crashed(self):
        gh = FakeGitHub(contents={})
        out = build_comments(DIFF, "sha", gh=gh, analyzer=analyzer_stub({}))
        assert out["comments"] == []
        assert any("app.py" in s for s in out["skipped"])

    def test_analysis_receives_the_whole_file_not_the_hunk(self):
        """The fragment problem (D6) is avoided by analysing full files."""
        received = {}

        def spy(code, lang):
            received["code"] = code
            return []

        build_comments(DIFF, "sha", gh=FakeGitHub(), analyzer=spy)
        assert received["code"] == FULL_FILE
        assert received["code"].startswith("import os"), "imports must be present"

    def test_local_checkout_is_preferred_over_the_api(self, tmp_path):
        (tmp_path / "app.py").write_text("import os\ndef handler():\n    pass\n")

        class ExplodingGitHub(FakeGitHub):
            def file_content(self, path, ref):
                raise AssertionError("should not hit the API when the file is on disk")

        received = {}

        def spy(code, lang):
            received["code"] = code
            return []

        build_comments(DIFF, "sha", gh=ExplodingGitHub(),
                       local_root=str(tmp_path), analyzer=spy)
        assert "def handler():" in received["code"]


# ─── API payload shape ──────────────────────────────────────────────────────────

class TestApiPayload:
    def test_uses_line_and_right_side(self):
        out = to_api_comments([{"path": "a.py", "line": 3, "message": "m",
                                "severity": "HIGH", "tool": "ruff"}])
        assert out[0]["line"] == 3
        assert out[0]["side"] == "RIGHT"
        assert out[0]["path"] == "a.py"

    def test_multiline_finding_becomes_a_range(self):
        out = to_api_comments([{"path": "a.py", "line": 3, "end_line": 6,
                                "message": "m", "severity": "MED", "tool": "rules"}])
        assert out[0]["start_line"] == 3
        assert out[0]["line"] == 6
        assert out[0]["start_side"] == "RIGHT"

    def test_single_line_finding_has_no_range_keys(self):
        out = to_api_comments([{"path": "a.py", "line": 3, "end_line": 3,
                                "message": "m", "severity": "MED", "tool": "rules"}])
        assert "start_line" not in out[0]

    def test_every_comment_carries_the_marker(self):
        out = to_api_comments([{"path": "a.py", "line": 1, "message": "m",
                                "severity": "LOW", "tool": "rules"}])
        assert MARKER in out[0]["body"]

    def test_comment_attributes_the_tool_and_rule(self):
        body = format_comment({"severity": "HIGH", "message": "m",
                               "tool": "eslint", "rule_id": "eqeqeq"})
        assert "eslint" in body and "eqeqeq" in body

    def test_comment_without_a_rule_id_still_renders(self):
        body = format_comment({"severity": "MED", "message": "m", "tool": "rules"})
        assert "rules" in body and "None" not in body


# ─── Reruns ─────────────────────────────────────────────────────────────────────

class TestReruns:
    def test_previous_comments_are_removed(self):
        gh = FakeGitHub(comments=[
            {"id": 1, "body": f"{MARKER}\nold finding"},
            {"id": 2, "body": "a human said something"},
            {"id": 3, "body": f"{MARKER}\nanother old finding"},
        ])
        removed = clear_previous(gh, 7)
        assert removed == 2
        assert gh.deleted == [1, 3]

    def test_human_comments_are_never_deleted(self):
        gh = FakeGitHub(comments=[{"id": 9, "body": "please rename this"}])
        clear_previous(gh, 7)
        assert gh.deleted == []

    def test_comment_with_no_body_is_tolerated(self):
        gh = FakeGitHub(comments=[{"id": 1, "body": None}])
        assert clear_previous(gh, 7) == 0


# ─── Review body ────────────────────────────────────────────────────────────────

class TestBody:
    def test_clean_run_says_so(self):
        body = format_body({"comments": [], "style": [], "skipped": []}, 3)
        assert "No issues found" in body
        assert MARKER in body

    def test_counts_are_pluralised(self):
        one = format_body({"comments": [{}], "style": [], "skipped": []}, 1)
        two = format_body({"comments": [{}, {}], "style": [], "skipped": []}, 1)
        assert "**1 issue**" in one
        assert "**2 issues**" in two

    def test_style_notes_are_summarised_in_a_details_block(self):
        body = format_body({
            "comments": [],
            "style": [{"path": "a.py", "line": 2, "message": "naming"}],
            "skipped": [],
        }, 1)
        assert "<details>" in body and "a.py:2" in body

    def test_skipped_files_are_disclosed(self):
        body = format_body({"comments": [], "style": [],
                            "skipped": ["big.py (contents unavailable)"]}, 1)
        assert "big.py" in body

    def test_body_states_the_scoping_rule(self):
        body = format_body({"comments": [], "style": [], "skipped": []}, 1)
        assert "changed lines" in body


# ─── Safety ─────────────────────────────────────────────────────────────────────

class TestSafety:
    def test_review_event_is_comment_never_request_changes(self):
        """A static analyser should inform a human reviewer, not block a merge.

        Asserts the payload actually sent, not the source text."""
        sent = {}

        client = pr.GitHub.__new__(pr.GitHub)
        client.token, client.repo = "t", "owner/repo"
        client._request = lambda method, path, body=None, **kw: sent.update(
            method=method, path=path, body=body)

        client.create_review(7, "deadbeef", "body", [{"path": "a.py", "line": 1, "body": "x"}])

        assert sent["method"] == "POST"
        assert sent["path"].endswith("/pulls/7/reviews")
        assert sent["body"]["event"] == "COMMENT"
        assert sent["body"]["commit_id"] == "deadbeef"
        assert len(sent["body"]["comments"]) == 1

    def test_token_is_required(self):
        with pytest.raises(pr.GitHubError):
            pr.GitHub("", "owner/repo")
