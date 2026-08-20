"""Unit tests for client-IP resolution and rate-limit table maintenance."""
import time

import pytest
from starlette.datastructures import Headers

from model.service import main


class _FakeClient:
    def __init__(self, host):
        self.host = host


class _FakeRequest:
    """Minimal stand-in for starlette's Request for _client_ip()."""

    def __init__(self, peer, headers=None):
        self.client = _FakeClient(peer) if peer else None
        self.headers = Headers(headers or {})


# ─── Client IP resolution ───────────────────────────────────────────────────────

class TestClientIP:
    def test_direct_connection_uses_peer(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", False)
        req = _FakeRequest("203.0.113.9")
        assert main._client_ip(req) == "203.0.113.9"

    def test_forwarded_header_ignored_when_proxy_untrusted(self, monkeypatch):
        """The header is caller-supplied; trusting it by default would let
        anyone bypass the limiter by rotating a spoofed value."""
        monkeypatch.setattr(main, "TRUST_PROXY", False)
        req = _FakeRequest("203.0.113.9", {"X-Forwarded-For": "1.2.3.4"})
        assert main._client_ip(req) == "203.0.113.9"

    def test_forwarded_header_used_when_proxy_trusted(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", True)
        monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 1)
        req = _FakeRequest("10.0.0.1", {"X-Forwarded-For": "198.51.100.7"})
        assert main._client_ip(req) == "198.51.100.7"

    def test_spoofed_prefix_is_discarded(self, monkeypatch):
        """A caller sending its own X-Forwarded-For gets that value pushed left
        when the trusted proxy appends the address it actually saw. With one
        trusted hop the rightmost entry is the real client."""
        monkeypatch.setattr(main, "TRUST_PROXY", True)
        monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 1)
        req = _FakeRequest("10.0.0.1", {"X-Forwarded-For": "1.2.3.4, 198.51.100.7"})
        assert main._client_ip(req) == "198.51.100.7"

    def test_two_trusted_hops_counts_from_the_right(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", True)
        monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 2)
        req = _FakeRequest("10.0.0.1", {"X-Forwarded-For": "1.2.3.4, 198.51.100.7, 10.0.0.5"})
        assert main._client_ip(req) == "198.51.100.7"

    def test_hops_exceeding_header_length_does_not_index_out_of_range(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", True)
        monkeypatch.setattr(main, "TRUSTED_PROXY_HOPS", 5)
        req = _FakeRequest("10.0.0.1", {"X-Forwarded-For": "198.51.100.7"})
        assert main._client_ip(req) == "198.51.100.7"

    def test_empty_forwarded_header_falls_back_to_peer(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", True)
        req = _FakeRequest("203.0.113.9", {"X-Forwarded-For": "   "})
        assert main._client_ip(req) == "203.0.113.9"

    def test_missing_client_returns_unknown(self, monkeypatch):
        monkeypatch.setattr(main, "TRUST_PROXY", False)
        assert main._client_ip(_FakeRequest(None)) == "unknown"


# ─── Rate-limit table maintenance ───────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _clean_rate_table():
    main._rate_windows.clear()
    yield
    main._rate_windows.clear()


class TestPruning:
    def test_idle_addresses_are_dropped(self, monkeypatch):
        now = time.time()
        main._rate_windows["stale"] = [now - 3600]
        main._rate_windows["active"] = [now]
        monkeypatch.setattr(main, "_last_prune", now - 10_000)

        main._prune_rate_windows(now)

        assert "stale" not in main._rate_windows
        assert "active" in main._rate_windows

    def test_prune_respects_its_interval(self, monkeypatch):
        """Sweeping on every request would be O(addresses) per call."""
        now = time.time()
        main._rate_windows["stale"] = [now - 3600]
        monkeypatch.setattr(main, "_last_prune", now)
        monkeypatch.setattr(main, "RATE_PRUNE_INTERVAL", 300)

        main._prune_rate_windows(now)

        assert "stale" in main._rate_windows

    def test_table_does_not_grow_without_bound(self, monkeypatch):
        now = time.time()
        for i in range(500):
            main._rate_windows[f"10.0.0.{i}"] = [now - 3600]
        monkeypatch.setattr(main, "_last_prune", now - 10_000)

        main._prune_rate_windows(now)

        assert len(main._rate_windows) == 0


class TestLimiter:
    def test_limit_of_zero_disables_limiting(self, monkeypatch):
        monkeypatch.setattr(main, "MAX_RPM", 0)
        for _ in range(50):
            assert main._is_rate_limited("1.1.1.1") is False

    def test_limit_trips_after_max_rpm_calls(self, monkeypatch):
        monkeypatch.setattr(main, "MAX_RPM", 3)
        assert [main._is_rate_limited("2.2.2.2") for _ in range(3)] == [False] * 3
        assert main._is_rate_limited("2.2.2.2") is True

    def test_addresses_are_limited_independently(self, monkeypatch):
        monkeypatch.setattr(main, "MAX_RPM", 2)
        main._is_rate_limited("3.3.3.3")
        main._is_rate_limited("3.3.3.3")
        assert main._is_rate_limited("3.3.3.3") is True
        assert main._is_rate_limited("4.4.4.4") is False
