"""Unit tests for the rule-based classifier in model/service/main.py."""
import pytest
from model.service.main import rule_classify


# ─── Python rules ──────────────────────────────────────────────────────────────

class TestPythonRules:
    def test_off_by_one_range_minus_one(self):
        code = "for i in range(len(arr) - 1):\n    print(arr[i])"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"
        assert "off-by-one" in reason.lower() or "range" in reason.lower()
        assert ls >= 1

    def test_off_by_one_range_plus_one(self):
        code = "for i in range(1, len(items) + 1):\n    pass"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"

    def test_integer_division_bug(self):
        code = "mid = len(arr) / 2"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"
        assert "//" in reason

    def test_mutable_default_arg(self):
        code = "def append_item(item, lst=[]):\n    lst.append(item)\n    return lst"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"
        assert "mutable" in reason.lower() or "shared" in reason.lower()

    def test_clean_code_no_rule(self):
        code = "def add(a, b):\n    return a + b"
        label, reason, ls, le = rule_classify(code, "python")
        assert label is None
        assert reason is None

    def test_line_number_accuracy(self):
        code = "x = 1\ny = 2\nfor i in range(len(arr) - 1):\n    pass"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"
        assert ls == 3  # Bug is on line 3

    def test_missing_return_none(self):
        code = (
            "def find(arr, val):\n"
            "    found = None\n"
            "    for x in arr:\n"
            "        if x == val:\n"
            "            found = x\n"
            "    return None\n"
        )
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"

    def test_wrong_comparison_direction(self):
        code = "if i > len(arr):\n    raise IndexError"
        label, reason, ls, le = rule_classify(code, "python")
        assert label == "bug"


# ─── JavaScript rules ───────────────────────────────────────────────────────────

class TestJavaScriptRules:
    def test_off_by_one_length(self):
        code = "for (let i = 0; i <= arr.length; i++) { console.log(arr[i]); }"
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "bug"
        assert "off-by-one" in reason.lower() or "<=" in reason

    def test_loose_equality(self):
        code = "if (x == null) { return; }"
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "bug"
        assert "===" in reason

    def test_assignment_in_conditional(self):
        code = "if (x = getValue()) { doSomething(); }"
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "bug"

    def test_var_instead_of_let(self):
        code = "function foo() { var x = 10; return x; }"
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "style"
        assert "let" in reason or "const" in reason

    def test_clean_js_code(self):
        code = "const add = (a, b) => a + b;"
        label, reason, ls, le = rule_classify(code, "javascript")
        # loose equality pattern won't match => unless strictly matching
        # Clean code with === should not be flagged
        assert label is None or label == "style"  # var is not present

    def test_typeof_null_gotcha(self):
        code = 'if (typeof obj === "object") { obj.method(); }'
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "style"
        assert "null" in reason

    def test_js_line_number_accuracy(self):
        code = "const x = 1;\nconst y = 2;\nfor (let i = 0; i <= arr.length; i++) { }"
        label, reason, ls, le = rule_classify(code, "javascript")
        assert label == "bug"
        assert ls == 3


# ─── Edge cases ────────────────────────────────────────────────────────────────

class TestEdgeCases:
    def test_empty_code_python(self):
        label, reason, ls, le = rule_classify("", "python")
        assert label is None

    def test_empty_code_js(self):
        label, reason, ls, le = rule_classify("", "javascript")
        assert label is None

    def test_single_line_python(self):
        label, reason, ls, le = rule_classify("x = 1", "python")
        assert label is None

    def test_returns_four_tuple(self):
        result = rule_classify("x = 1", "python")
        assert len(result) == 4

    def test_line_start_le_line_end(self):
        code = "for i in range(len(arr) - 1):\n    pass"
        _, _, ls, le = rule_classify(code, "python")
        assert ls <= le

    def test_unknown_lang_returns_none(self):
        label, reason, ls, le = rule_classify("var x = 1;", "unknown_lang")
        assert label is None
