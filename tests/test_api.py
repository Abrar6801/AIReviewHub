"""Integration tests for the FastAPI review service."""
import pytest
from fastapi.testclient import TestClient
from model.service.main import app

client = TestClient(app, raise_server_exceptions=True)


# ─── Health endpoint ────────────────────────────────────────────────────────────

class TestHealth:
    def test_health_returns_200(self):
        resp = client.get("/v1/health")
        assert resp.status_code == 200

    def test_health_has_required_fields(self):
        data = client.get("/v1/health").json()
        assert data["ok"] is True
        assert "version" in data
        assert "uptime_s" in data
        assert "backend" in data
        assert "baseline_loaded" in data

    def test_health_uptime_positive(self):
        data = client.get("/v1/health").json()
        assert data["uptime_s"] >= 0


# ─── Input validation ───────────────────────────────────────────────────────────

class TestValidation:
    def test_empty_code_returns_422(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": "   "})
        assert resp.status_code == 422

    def test_invalid_lang_returns_422(self):
        resp = client.post("/v1/review/snippet", json={"lang": "ruby", "code": "puts 'hi'"})
        assert resp.status_code == 422

    def test_missing_code_returns_422(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python"})
        assert resp.status_code == 422

    def test_oversized_code_returns_422(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": "x" * 200_001})
        assert resp.status_code == 422


# ─── Python snippets ────────────────────────────────────────────────────────────

PYTHON_OFF_BY_ONE = (
    "def process(arr):\n"
    "    for i in range(len(arr) - 1):\n"
    "        print(arr[i])\n"
)

PYTHON_CLEAN = (
    "def add(a: int, b: int) -> int:\n"
    "    return a + b\n"
)

PYTHON_MUTABLE_DEFAULT = (
    "def collect(item, results=[]):\n"
    "    results.append(item)\n"
    "    return results\n"
)


class TestPythonSnippets:
    def test_off_by_one_returns_bug(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_OFF_BY_ONE})
        assert resp.status_code == 200
        data = resp.json()
        assert len(data["findings"]) > 0
        assert data["findings"][0]["category"] == "bug"

    def test_off_by_one_has_correct_line(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_OFF_BY_ONE})
        finding = resp.json()["findings"][0]
        assert finding["line_start"] == 2  # Bug is on line 2

    def test_mutable_default_returns_bug(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_MUTABLE_DEFAULT})
        assert resp.status_code == 200
        data = resp.json()
        assert data["findings"][0]["category"] == "bug"

    def test_response_schema(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        assert resp.status_code == 200
        data = resp.json()
        assert "review_id" in data
        assert "findings" in data
        assert "latency_ms" in data
        assert isinstance(data["latency_ms"], int)

    def test_finding_schema(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        finding = resp.json()["findings"][0]
        assert "file_path" in finding
        assert "line_start" in finding
        assert "line_end" in finding
        assert "category" in finding
        assert "severity" in finding
        assert "confidence" in finding
        assert "explanation" in finding

    def test_confidence_in_range(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        finding = resp.json()["findings"][0]
        assert 0.0 <= finding["confidence"] <= 1.0

    def test_severity_valid(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        finding = resp.json()["findings"][0]
        assert finding["severity"] in {"LOW", "MED", "HIGH"}

    def test_category_valid(self):
        resp = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        finding = resp.json()["findings"][0]
        assert finding["category"] in {"bug", "style", "clean"}

    def test_review_ids_are_unique(self):
        r1 = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        r2 = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN + "\n"})
        assert r1.json()["review_id"] != r2.json()["review_id"]

    def test_file_path_in_finding(self):
        resp = client.post(
            "/v1/review/snippet",
            json={"lang": "python", "code": PYTHON_CLEAN, "file_path": "src/utils.py"},
        )
        assert resp.json()["findings"][0]["file_path"] == "src/utils.py"


# ─── JavaScript snippets ────────────────────────────────────────────────────────

JS_OFF_BY_ONE = (
    "function sum(arr) {\n"
    "  let total = 0;\n"
    "  for (let i = 0; i <= arr.length; i++) {\n"
    "    total += arr[i];\n"
    "  }\n"
    "  return total;\n"
    "}\n"
)

JS_LOOSE_EQ = "if (x == null) { return; }"

JS_CLEAN = "const add = (a, b) => a + b;"


class TestJavaScriptSnippets:
    def test_off_by_one_returns_bug(self):
        resp = client.post("/v1/review/snippet", json={"lang": "javascript", "code": JS_OFF_BY_ONE})
        assert resp.status_code == 200
        data = resp.json()
        assert data["findings"][0]["category"] == "bug"

    def test_off_by_one_correct_line(self):
        resp = client.post("/v1/review/snippet", json={"lang": "javascript", "code": JS_OFF_BY_ONE})
        finding = resp.json()["findings"][0]
        assert finding["line_start"] == 3

    def test_loose_equality_returns_bug(self):
        resp = client.post("/v1/review/snippet", json={"lang": "javascript", "code": JS_LOOSE_EQ})
        assert resp.status_code == 200
        assert resp.json()["findings"][0]["category"] == "bug"

    def test_clean_js_returns_200(self):
        resp = client.post("/v1/review/snippet", json={"lang": "javascript", "code": JS_CLEAN})
        assert resp.status_code == 200

    def test_latency_is_reasonable(self):
        resp = client.post("/v1/review/snippet", json={"lang": "javascript", "code": JS_CLEAN})
        assert resp.json()["latency_ms"] < 5000


# ─── Caching ────────────────────────────────────────────────────────────────────

class TestCaching:
    def test_same_code_returns_same_findings(self):
        payload = {"lang": "python", "code": PYTHON_OFF_BY_ONE}
        r1 = client.post("/v1/review/snippet", json=payload)
        r2 = client.post("/v1/review/snippet", json=payload)
        assert r1.json()["findings"] == r2.json()["findings"]

    def test_different_code_different_review_id(self):
        r1 = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_CLEAN})
        r2 = client.post("/v1/review/snippet", json={"lang": "python", "code": PYTHON_OFF_BY_ONE})
        assert r1.json()["review_id"] != r2.json()["review_id"]

    def test_different_lang_same_code_independent(self):
        code = "x = 1"
        r_py = client.post("/v1/review/snippet", json={"lang": "python", "code": code})
        r_js = client.post("/v1/review/snippet", json={"lang": "javascript", "code": code})
        assert r_py.status_code == 200
        assert r_js.status_code == 200
