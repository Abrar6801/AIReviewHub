"""Tests for fragment-aware analysis.

Users paste single functions. Static analysers assume a complete module, so
every reference to a module-level import gets reported as an undefined name.
Measured over 164 functions from ten mature libraries, that one behaviour
flagged 80.5% of working code as containing a bug. These tests pin the fix.
"""
import pytest

from model.service.main import _is_fragment, run_pyflakes


# ─── Fragment detection ─────────────────────────────────────────────────────────

class TestIsFragment:
    def test_bare_function_is_a_fragment(self):
        assert _is_fragment("def f(x):\n    return json.dumps(x)\n", "python")

    def test_module_with_import_is_not_a_fragment(self):
        assert not _is_fragment("import json\n\ndef f(x):\n    return json.dumps(x)\n", "python")

    def test_from_import_counts(self):
        assert not _is_fragment("from json import dumps\n\ndef f(x):\n    return dumps(x)\n", "python")

    def test_js_bare_function_is_a_fragment(self):
        assert _is_fragment("function f(x) { return lodash.map(x); }\n", "javascript")

    def test_js_require_is_not_a_fragment(self):
        assert not _is_fragment("const _ = require('lodash');\nfunction f(x) { return _.map(x); }\n",
                                "javascript")

    def test_js_esm_import_is_not_a_fragment(self):
        assert not _is_fragment("import _ from 'lodash';\nfunction f(x) { return _.map(x); }\n",
                                "javascript")

    def test_the_word_import_in_a_string_does_not_count(self):
        assert _is_fragment("def f():\n    return 'please import this'\n", "python")


# ─── Undefined names in fragments ───────────────────────────────────────────────

FRAGMENT = (
    "def check_compatibility(urllib3_version, chardet_version):\n"
    "    warnings.warn('checking', DeprecationWarning)\n"
    "    major, minor, patch = urllib3_version.split('.')\n"
    "    return major\n"
)

SELF_CONTAINED = (
    "import warnings\n"
    "\n"
    "def check(value):\n"
    "    warnings.warn('checking')\n"
    "    return undefined_typo_here\n"
)


def _undefined(findings):
    return [f for f in findings if "undefined name" in f["message"].lower()]


class TestUndefinedNameDowngrade:
    def test_fragment_undefined_name_is_not_a_bug(self):
        """`warnings` is imported at module scope in the real file. Reporting it
        as a HIGH-severity bug is the largest single false-positive source."""
        hits = _undefined(run_pyflakes(FRAGMENT))
        assert hits, "pyflakes should still notice the name"
        for h in hits:
            assert h["category"] == "style"
            assert h["severity"] == "LOW"

    def test_fragment_finding_says_why_it_is_uncertain(self):
        hits = _undefined(run_pyflakes(FRAGMENT))
        assert "may be defined outside this snippet" in hits[0]["message"]

    def test_fragment_finding_carries_low_confidence(self):
        hits = _undefined(run_pyflakes(FRAGMENT))
        assert hits[0]["confidence"] < 0.5

    def test_self_contained_module_keeps_undefined_name_as_a_bug(self):
        """With imports present, an unresolved name is much more likely a typo."""
        hits = [f for f in _undefined(run_pyflakes(SELF_CONTAINED))
                if "undefined_typo_here" in f["message"]]
        assert hits, "the genuine typo should still be reported"
        assert hits[0]["category"] == "bug"
        assert hits[0]["severity"] == "HIGH"

    def test_real_defects_in_a_fragment_are_still_bugs(self):
        """The downgrade must be narrow: only unresolved names, nothing else."""
        code = "def f(a, b):\n    return a.b.c(\n"
        findings = run_pyflakes(code)
        assert any(f["category"] == "bug" for f in findings), \
            "a syntax error in a fragment is still a bug"


# ─── The measured outcome this protects ─────────────────────────────────────────

class TestFalsePositiveBudget:
    LIBRARY_FUNCTIONS = [
        # Shapes taken from the mined corpus: real functions that reference
        # module-scope names and contain no defect.
        "def unicode_is_ascii(u_string):\n"
        "    assert isinstance(u_string, str)\n"
        "    try:\n"
        "        u_string.encode('ascii')\n"
        "        return True\n"
        "    except UnicodeEncodeError:\n"
        "        return False\n",

        "def super_len(o):\n"
        "    total_length = None\n"
        "    current_position = 0\n"
        "    if hasattr(o, '__len__'):\n"
        "        total_length = len(o)\n"
        "    elif hasattr(o, 'len'):\n"
        "        total_length = o.len\n"
        "    return max(0, total_length - current_position)\n",

        "def get_encoding_from_headers(headers):\n"
        "    content_type = headers.get('content-type')\n"
        "    if not content_type:\n"
        "        return None\n"
        "    content_type, params = _parse_content_type_header(content_type)\n"
        "    if 'charset' in params:\n"
        "        return params['charset'].strip(\"'\\\"\")\n",
    ]

    @pytest.mark.parametrize("code", LIBRARY_FUNCTIONS)
    def test_working_library_code_draws_no_bug_finding(self, code):
        bugs = [f for f in run_pyflakes(code) if f["category"] == "bug"]
        assert bugs == [], f"false positive on working code: {bugs}"
