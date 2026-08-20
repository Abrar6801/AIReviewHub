"""Unit tests for the rule registry in model/service/main.py.

One test per rule, plus the behaviours the registry exists to provide:
returning every match rather than the first, and standing down when a static
analyser already covers the same check.
"""
import pytest

from model.service.main import _RULES, _MAX_MATCHES_PER_RULE, run_rules


def _ids(findings):
    return [f["rule_id"] for f in findings]


def _by_id(findings, rule_id):
    return [f for f in findings if f["rule_id"] == rule_id]


# ─── Registry integrity ─────────────────────────────────────────────────────────

class TestRegistry:
    def test_rule_ids_are_unique(self):
        ids = [r.id for r in _RULES]
        assert len(ids) == len(set(ids))

    def test_every_rule_declares_a_known_language(self):
        assert {r.lang for r in _RULES} == {"python", "javascript"}

    def test_every_rule_has_a_message_and_valid_severity(self):
        for r in _RULES:
            assert r.message.strip(), f"{r.id} has an empty message"
            assert r.severity in {"HIGH", "MED", "LOW"}, f"{r.id} has severity {r.severity}"
            assert r.category in {"bug", "style"}, f"{r.id} has category {r.category}"

    def test_superseding_tools_are_real_analysers(self):
        for r in _RULES:
            if r.superseded_by:
                assert r.superseded_by in {"ruff", "pyflakes", "eslint"}


# ─── Python rules, one test each ────────────────────────────────────────────────

class TestPythonRules:
    def test_off_by_one_range_len(self):
        f = run_rules("for i in range(len(arr) - 1):\n    print(arr[i])", "python")
        assert "py-off-by-one-range-len" in _ids(f)

    def test_off_by_one_range_plus(self):
        f = run_rules("for i in range(1, len(items) + 1):\n    pass", "python")
        assert "py-off-by-one-range-plus" in _ids(f)

    def test_len_true_division(self):
        f = run_rules("mid = len(arr) / 2", "python")
        hits = _by_id(f, "py-len-true-division")
        assert hits and "//" in hits[0]["message"]

    def test_mutable_default(self):
        f = run_rules("def append_item(item, lst=[]):\n    return lst", "python")
        assert "py-mutable-default" in _ids(f)

    def test_mutable_default_dict_and_tuple(self):
        assert "py-mutable-default" in _ids(run_rules("def f(a, b={}):\n    pass", "python"))
        assert "py-mutable-default" in _ids(run_rules("def f(a, b=()):\n    pass", "python"))

    def test_bare_except_pass(self):
        f = run_rules("try:\n    go()\nexcept:\n    pass\n", "python")
        assert "py-bare-except-pass" in _ids(f)

    def test_boundary_gt_len(self):
        f = run_rules("if i > len(arr):\n    raise IndexError", "python")
        assert "py-boundary-gt-len" in _ids(f)

    def test_clean_python_produces_nothing(self):
        assert run_rules("def add(a, b):\n    return a + b\n", "python") == []


# ─── JavaScript rules, one test each ────────────────────────────────────────────

class TestJavaScriptRules:
    def test_off_by_one_length(self):
        f = run_rules("for (let i = 0; i <= arr.length; i++) { }", "javascript")
        assert "js-off-by-one-length" in _ids(f)

    def test_typeof_object_null(self):
        f = run_rules('if (typeof obj === "object") { obj.m(); }', "javascript")
        hits = _by_id(f, "js-typeof-object-null")
        assert hits and hits[0]["category"] == "style"
        assert "null" in hits[0]["message"]

    def test_loose_equality(self):
        f = run_rules("if (x == null) { return; }", "javascript")
        assert "js-loose-equality" in _ids(f)

    def test_strict_equality_not_flagged(self):
        assert "js-loose-equality" not in _ids(run_rules("if (x === null) { return; }", "javascript"))

    def test_assign_in_condition(self):
        f = run_rules("if (x = getValue()) { run(); }", "javascript")
        assert "js-assign-in-condition" in _ids(f)

    def test_var_declaration(self):
        f = run_rules("function foo() { var x = 10; return x; }", "javascript")
        hits = _by_id(f, "js-var")
        assert hits and hits[0]["category"] == "style"

    def test_float_equality(self):
        f = run_rules("if (0.1 + 0.2 === 0.3) { }", "javascript")
        assert "js-float-equality" in _ids(f)

    def test_clean_js_produces_nothing(self):
        assert run_rules("const add = (a, b) => a + b;\n", "javascript") == []


# ─── The regression the registry was built to fix ───────────────────────────────

class TestAllMatchesReported:
    def test_two_distinct_defects_both_reported(self):
        """Previously rule_classify returned on the first match, so only one of
        these two defects was ever reported."""
        code = (
            "def f(a, items=[]):\n"
            "    for i in range(len(a) - 1):\n"
            "        items.append(a[i])\n"
            "    return items\n"
        )
        ids = _ids(run_rules(code, "python"))
        assert "py-mutable-default" in ids
        assert "py-off-by-one-range-len" in ids

    def test_repeated_occurrences_each_reported(self):
        code = "var a = 1;\nvar b = 2;\nvar c = 3;\n"
        hits = _by_id(run_rules(code, "javascript"), "js-var")
        assert [h["line"] for h in hits] == [1, 2, 3]

    def test_occurrences_capped_per_rule(self):
        code = "".join(f"var v{i} = {i};\n" for i in range(50))
        hits = _by_id(run_rules(code, "javascript"), "js-var")
        assert len(hits) == _MAX_MATCHES_PER_RULE


# ─── Supersession ───────────────────────────────────────────────────────────────

class TestSupersession:
    def test_rule_stands_down_when_analyser_present(self):
        code = "if (x == null) { return; }"
        assert "js-loose-equality" in _ids(run_rules(code, "javascript"))
        assert "js-loose-equality" not in _ids(
            run_rules(code, "javascript", frozenset({"eslint"}))
        )

    def test_unsuperseded_rule_still_fires(self):
        code = "for (let i = 0; i <= arr.length; i++) { }"
        assert "js-off-by-one-length" in _ids(
            run_rules(code, "javascript", frozenset({"eslint"}))
        )

    def test_python_rules_stand_down_for_ruff(self):
        code = "def f(a, items=[]):\n    return items\n"
        assert "py-mutable-default" in _ids(run_rules(code, "python"))
        assert "py-mutable-default" not in _ids(run_rules(code, "python", frozenset({"ruff"})))

    def test_unrelated_tool_does_not_suppress(self):
        code = "def f(a, items=[]):\n    return items\n"
        assert "py-mutable-default" in _ids(run_rules(code, "python", frozenset({"eslint"})))


# ─── Line numbers ───────────────────────────────────────────────────────────────

class TestLineNumbers:
    def test_reports_the_matching_line_not_line_one(self):
        code = "x = 1\ny = 2\nfor i in range(len(arr) - 1):\n    pass\n"
        hits = _by_id(run_rules(code, "python"), "py-off-by-one-range-len")
        assert hits[0]["line"] == 3

    def test_js_reports_the_matching_line(self):
        code = "const x = 1;\nconst y = 2;\nfor (let i = 0; i <= arr.length; i++) { }\n"
        hits = _by_id(run_rules(code, "javascript"), "js-off-by-one-length")
        assert hits[0]["line"] == 3

    def test_line_start_never_exceeds_line_end(self):
        code = "try:\n    go()\nexcept:\n    pass\n"
        for f in run_rules(code, "python"):
            assert f["line"] <= f["end_line"]

    def test_multiline_match_spans_lines(self):
        code = "try:\n    go()\nexcept:\n    pass\n"
        hits = _by_id(run_rules(code, "python"), "py-bare-except-pass")
        assert hits[0]["line"] == 3
        assert hits[0]["end_line"] >= 4


# ─── Edge cases ─────────────────────────────────────────────────────────────────

class TestEdgeCases:
    @pytest.mark.parametrize("lang", ["python", "javascript"])
    def test_empty_code(self, lang):
        assert run_rules("", lang) == []

    def test_unknown_language_matches_nothing(self):
        assert run_rules("var x = 1;", "ruby") == []

    def test_findings_carry_the_required_keys(self):
        for f in run_rules("var x = 1;", "javascript"):
            assert {"line", "end_line", "message", "category",
                    "severity", "tool", "rule_id", "confidence"} <= set(f)
            assert f["tool"] == "rules"


# ─── Literal masking ────────────────────────────────────────────────────────────

class TestLiteralMasking:
    """The rules are regexes over text, so without masking they match inside
    strings and comments. Measured on this repo's own pull request, that
    reported the rule patterns in main.py and the fixtures in this file as
    off-by-one bugs."""

    def test_pattern_inside_a_python_string_is_not_flagged(self):
        code = 'p = re.compile(r"range(len(x) - 1)")\n'
        assert run_rules(code, "python") == []

    def test_pattern_inside_a_python_comment_is_not_flagged(self):
        code = "# beware of range(len(x) - 1) here\nx = 1\n"
        assert run_rules(code, "python") == []

    def test_pattern_inside_a_docstring_is_not_flagged(self):
        code = 'def f():\n    """Avoid range(len(x) - 1)."""\n    return 1\n'
        assert run_rules(code, "python") == []

    def test_real_code_next_to_a_masked_string_is_still_flagged(self):
        code = 'note = "range(len(x) - 1)"\nfor i in range(len(arr) - 1):\n    pass\n'
        hits = _by_id(run_rules(code, "python"), "py-off-by-one-range-len")
        assert len(hits) == 1
        assert hits[0]["line"] == 2, "line numbers must survive masking"

    def test_masking_preserves_length_and_line_count(self):
        from model.service.main import _mask_literals
        code = 'a = "one"\n# two\nb = 3\n'
        masked = _mask_literals(code, "python")
        assert len(masked) == len(code)
        assert masked.count("\n") == code.count("\n")

    def test_unparseable_python_is_left_alone(self):
        from model.service.main import _mask_literals
        code = "def f(:\n  'unclosed\n"
        assert _mask_literals(code, "python") == code

    def test_js_pattern_inside_a_string_is_not_flagged(self):
        code = 'const msg = "for (i = 0; i <= arr.length; i++)";\n'
        assert _by_id(run_rules(code, "javascript"), "js-off-by-one-length") == []

    def test_js_pattern_inside_a_line_comment_is_not_flagged(self):
        code = "// var x = 1;\nconst y = 2;\n"
        assert _by_id(run_rules(code, "javascript"), "js-var") == []

    def test_js_pattern_inside_a_block_comment_is_not_flagged(self):
        code = "/* var x = 1; */\nconst y = 2;\n"
        assert _by_id(run_rules(code, "javascript"), "js-var") == []

    def test_js_real_code_after_a_comment_is_still_flagged(self):
        code = "// nothing here\nvar y = 2;\n"
        hits = _by_id(run_rules(code, "javascript"), "js-var")
        assert hits and hits[0]["line"] == 2

    def test_rule_needing_literals_still_sees_them(self):
        """js-typeof-object-null exists to inspect a quoted type name, so it
        opts out of masking via needs_literals."""
        code = 'if (typeof obj === "object") { obj.m(); }\n'
        assert _by_id(run_rules(code, "javascript"), "js-typeof-object-null")

    def test_only_the_opted_out_rule_sees_literals(self):
        opted = [r.id for r in _RULES if r.needs_literals]
        assert opted == ["js-typeof-object-null"], \
            "adding needs_literals to a rule reintroduces string false positives"
