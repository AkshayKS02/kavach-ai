"""Offline tests for Phase 1G / 1G.4 atomic single- and multi-quota rate limiting."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor
from pathlib import Path
import sqlite3
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.testclient import TestClient
import pytest

from app.config import Settings, load_settings
from app.main import create_app
from app.rate_limit import (
    MAX_LIMIT,
    MAX_WINDOW_SECONDS,
    BatchRateLimitDecision,
    RateLimitCheck,
    RateLimitDecision,
    RateLimitUnavailableError,
    SqliteRateLimiter,
    SupabaseRateLimiter,
    make_bucket_key,
    validate_rate_limit_params,
)
from tests.test_api import _make_sharp_jpeg


class _FailingLimiter:
    backend_name = "failing"

    def consume(self, scope: str, subject: str, window_seconds: int, limit: int, now_ts=None):
        _ = (scope, subject, window_seconds, limit, now_ts)
        raise RateLimitUnavailableError("Limiter outage simulated")

    def consume_batch(self, checks: list[RateLimitCheck], now_ts=None):
        _ = (checks, now_ts)
        raise RateLimitUnavailableError("Limiter outage simulated")


class _FakeRpcClient:
    def __init__(self, payload=None, exc: Exception | None = None):
        self._payload = payload
        self._exc = exc
        self.calls: list[tuple[str, dict]] = []

    def rpc(self, name: str, params: dict):
        self.calls.append((name, params))
        exc = self._exc
        payload = self._payload

        def _execute():
            if exc is not None:
                raise exc
            return SimpleNamespace(data=payload)

        return SimpleNamespace(execute=_execute)


def _read_bucket_count(db_path: Path, scope: str, subject: str, window_seconds: int, now_ts: int) -> int:
    key = make_bucket_key(scope, subject)
    window_start = (now_ts // window_seconds) * window_seconds
    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute(
            "select count from rate_limit_buckets where bucket_key = ? and window_start = ?",
            (key, window_start),
        ).fetchone()
    return int(row[0]) if row is not None else 0


def _read_current_count(db_path: Path, scope: str, subject: str) -> int:
    key = make_bucket_key(scope, subject)
    with sqlite3.connect(str(db_path)) as conn:
        row = conn.execute(
            "select coalesce(sum(count), 0) from rate_limit_buckets where bucket_key = ?",
            (key,),
        ).fetchone()
    return int(row[0]) if row is not None else 0


def _scan_checks(device_id: str, min_limit: int, day_limit: int, global_limit: int | None = None) -> list[RateLimitCheck]:
    checks: list[RateLimitCheck] = []
    if global_limit is not None:
        checks.append(
            RateLimitCheck("scan_global_day", "scan_global_day", "all", 86400, global_limit, "global")
        )
    checks.extend(
        [
            RateLimitCheck("scan_dev_day", "scan_dev_day", device_id, 86400, day_limit, "dev_day"),
            RateLimitCheck("scan_dev_min", "scan_dev_min", device_id, 60, min_limit, "dev_min"),
        ]
    )
    return checks


def _mp_batch_worker(args: tuple[str, str, int, int, int, int]) -> tuple[str, bool, str | None]:
    db_path_str, device_id, min_limit, day_limit, global_limit, now_ts = args
    limiter = SqliteRateLimiter(Path(db_path_str))
    dec = limiter.consume_batch(_scan_checks(device_id, min_limit, day_limit, global_limit), now_ts=now_ts)
    return device_id, dec.allowed, dec.denied_label


def _strict_client(tmp_path: Path, rate_limiter=None, **overrides) -> TestClient:
    cfg = Settings(
        mock_ai=True,
        supabase_url=None,
        supabase_service_role_key=None,
        local_db_path=tmp_path / "kavach.db",
        local_storage_dir=tmp_path / "storage",
        device_token_pepper="x" * 40,
        auth_require_device_token=True,
        allow_legacy_device_id=False,
        **overrides,
    )
    return TestClient(create_app(settings=cfg, rate_limiter=rate_limiter))


def test_config_strict_validation_for_global_cap_and_proxy_hops(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Default preserves trust_proxy_headers=False and unset global cap=None.
    monkeypatch.delenv("RATE_LIMIT_SCAN_GLOBAL_PER_DAY", raising=False)
    monkeypatch.delenv("RATE_LIMIT_TRUSTED_PROXY_HOPS", raising=False)
    monkeypatch.delenv("RATE_LIMIT_TRUST_PROXY_HEADERS", raising=False)
    cfg = load_settings()
    assert cfg.rate_limit_trust_proxy_headers is False
    assert cfg.rate_limit_scan_global_per_day is None
    assert cfg.rate_limit_trusted_proxy_hops == 1

    # Valid positive integer works.
    monkeypatch.setenv("RATE_LIMIT_SCAN_GLOBAL_PER_DAY", "150")
    monkeypatch.setenv("RATE_LIMIT_TRUSTED_PROXY_HOPS", "2")
    cfg_ok = load_settings()
    assert cfg_ok.rate_limit_scan_global_per_day == 150
    assert cfg_ok.rate_limit_trusted_proxy_hops == 2

    # Invalid non-empty global cap must fail loudly — never silently disable.
    for bad in ("0", "-5", "100x", "12.5"):
        monkeypatch.setenv("RATE_LIMIT_SCAN_GLOBAL_PER_DAY", bad)
        with pytest.raises(ValueError, match="RATE_LIMIT_SCAN_GLOBAL_PER_DAY"):
            load_settings()

    monkeypatch.delenv("RATE_LIMIT_SCAN_GLOBAL_PER_DAY", raising=False)
    for bad in ("0", "-1", "abc", "1.5"):
        monkeypatch.setenv("RATE_LIMIT_TRUSTED_PROXY_HOPS", bad)
        with pytest.raises(ValueError, match="RATE_LIMIT_TRUSTED_PROXY_HOPS"):
            load_settings()


def test_parameter_validation_and_bucket_key_guards() -> None:
    assert validate_rate_limit_params(1, 1) == (1, 1)
    assert validate_rate_limit_params(MAX_WINDOW_SECONDS, MAX_LIMIT) == (
        MAX_WINDOW_SECONDS,
        MAX_LIMIT,
    )
    for bad_w, bad_l in [
        (0, 10),
        (-5, 10),
        (MAX_WINDOW_SECONDS + 1, 10),
        (None, 10),  # type: ignore[arg-type]
        (True, 10),  # type: ignore[arg-type]
        (60, 0),
        (60, -1),
        (60, MAX_LIMIT + 1),
        (60, None),  # type: ignore[arg-type]
        (60, False),  # type: ignore[arg-type]
    ]:
        with pytest.raises(ValueError):
            validate_rate_limit_params(bad_w, bad_l)

    with pytest.raises(ValueError):
        make_bucket_key("bad-scope!", "dev-1")
    with pytest.raises(ValueError):
        make_bucket_key("a" * 65, "dev-1")
    with pytest.raises(ValueError):
        make_bucket_key("", "dev-1")
    with pytest.raises(ValueError):
        make_bucket_key("scan_dev_min", None)  # type: ignore[arg-type]

    key = make_bucket_key("scan_dev_min", "x" * 10_000)
    assert key.startswith("rl:scan_dev_min:")
    assert len(key) <= 128


def test_atomic_batch_global_limit_minus_one_concurrency_threads_and_processes(tmp_path: Path) -> None:
    # Threads: global cap = 3, seed 2 consumed -> strictly 1 of 8 concurrent devices wins!
    t_db = tmp_path / "batch_threads.db"
    t_lim = SqliteRateLimiter(t_db)
    now_ts = 1_700_000_000
    assert t_lim.consume_batch(_scan_checks("seed-1", 10, 10, 3), now_ts=now_ts).allowed
    assert t_lim.consume_batch(_scan_checks("seed-2", 10, 10, 3), now_ts=now_ts).allowed

    def _attempt(idx: int) -> tuple[str, bool, str | None]:
        dev_id = f"race-dev-{idx}"
        dec = t_lim.consume_batch(_scan_checks(dev_id, 10, 10, 3), now_ts=now_ts)
        return dev_id, dec.allowed, dec.denied_label

    with ThreadPoolExecutor(max_workers=8) as pool:
        outcomes = list(pool.map(_attempt, range(8)))

    winners = [o for o in outcomes if o[1]]
    losers = [o for o in outcomes if not o[1]]
    assert len(winners) == 1
    assert len(losers) == 7
    assert all(o[2] == "scan_global_day" for o in losers)
    assert _read_bucket_count(t_db, "scan_global_day", "all", 86400, now_ts) == 3
    # Every losing device MUST have 0 consumed on both personal day and minute quotas!
    for dev_id, _ok, _lbl in losers:
        assert _read_bucket_count(t_db, "scan_dev_day", dev_id, 86400, now_ts) == 0
        assert _read_bucket_count(t_db, "scan_dev_min", dev_id, 60, now_ts) == 0

    # Multi-process: global cap = 2, 6 distinct devices race across 3 OS processes!
    mp_db = tmp_path / "batch_mp.db"
    SqliteRateLimiter(mp_db)
    mp_tasks = [(str(mp_db), f"mp-dev-{i}", 10, 10, 2, now_ts) for i in range(6)]
    with ProcessPoolExecutor(max_workers=3) as pool:
        mp_outcomes = list(pool.map(_mp_batch_worker, mp_tasks))

    mp_winners = [o for o in mp_outcomes if o[1]]
    mp_losers = [o for o in mp_outcomes if not o[1]]
    assert len(mp_winners) == 2
    assert len(mp_losers) == 4
    assert all(o[2] == "scan_global_day" for o in mp_losers)
    for dev_id, _ok, _lbl in mp_losers:
        assert _read_bucket_count(mp_db, "scan_dev_day", dev_id, 86400, now_ts) == 0
        assert _read_bucket_count(mp_db, "scan_dev_min", dev_id, 60, now_ts) == 0


def test_atomic_batch_rejections_and_utc_midnight_boundary(tmp_path: Path) -> None:
    db_path = tmp_path / "batch_boundary.db"
    lim = SqliteRateLimiter(db_path)

    # Just before UTC midnight (day 20000 ends at 1_728_000_000).
    before_midnight = 1_728_000_000 - 1
    after_midnight = 1_728_000_000

    # Exhaust device MINUTE limit (limit=1) -> does NOT consume daily or global!
    assert lim.consume_batch(_scan_checks("dev-min", min_limit=1, day_limit=5, global_limit=5), now_ts=before_midnight).allowed
    min_denied = lim.consume_batch(_scan_checks("dev-min", min_limit=1, day_limit=5, global_limit=5), now_ts=before_midnight)
    assert min_denied.allowed is False and min_denied.denied_label == "scan_dev_min"
    assert min_denied.retry_after_seconds == 1
    assert _read_bucket_count(db_path, "scan_dev_day", "dev-min", 86400, before_midnight) == 1
    assert _read_bucket_count(db_path, "scan_global_day", "all", 86400, before_midnight) == 1

    # Exhaust device DAILY limit (limit=1) -> retry_after=1s right before UTC midnight, resets at midnight!
    assert lim.consume_batch(_scan_checks("dev-day", min_limit=10, day_limit=1, global_limit=10), now_ts=before_midnight).allowed
    day_denied = lim.consume_batch(_scan_checks("dev-day", min_limit=10, day_limit=1, global_limit=10), now_ts=before_midnight)
    assert day_denied.allowed is False and day_denied.denied_label == "scan_dev_day"
    assert day_denied.retry_after_seconds == 1
    # Minute count for dev-day stays 1 (not bumped by daily denial) and global stays 2.
    assert _read_bucket_count(db_path, "scan_dev_min", "dev-day", 60, before_midnight) == 1
    assert _read_bucket_count(db_path, "scan_global_day", "all", 86400, before_midnight) == 2

    # Exactly at UTC midnight, daily bucket rolls cleanly and scan succeeds.
    midnight_ok = lim.consume_batch(_scan_checks("dev-day", min_limit=10, day_limit=1, global_limit=10), now_ts=after_midnight)
    assert midnight_ok.allowed is True
    assert _read_bucket_count(db_path, "scan_dev_day", "dev-day", 86400, after_midnight) == 1


def test_sqlite_expired_row_cleanup_and_hashed_keys(tmp_path: Path) -> None:
    db_path = tmp_path / "rl_prune.db"
    limiter = SqliteRateLimiter(db_path)
    limiter.consume("scan_dev_min", "old-raw-secret", 60, 5, now_ts=600)
    limiter.consume("scan_dev_min", "new-raw-secret", 60, 5, now_ts=1200)
    with sqlite3.connect(str(db_path)) as conn:
        remaining = [r[0] for r in conn.execute("select bucket_key from rate_limit_buckets").fetchall()]
    assert remaining == [make_bucket_key("scan_dev_min", "new-raw-secret")]
    assert "new-raw-secret" not in remaining[0]


def test_supabase_rate_limiter_single_and_batch_rpcs_fail_closed() -> None:
    # Single RPC: 3 args only, no p_now_epoch, clamps retry_after.
    single_client = _FakeRpcClient(
        payload={"allowed": False, "current_count": 7, "retry_after_seconds": 999999}
    )
    single_lim = SupabaseRateLimiter(Settings(mock_ai=True), client=single_client)
    assert single_lim.consume("scan_dev_min", "dev-123", 60, 6) == RateLimitDecision(
        allowed=False, retry_after_seconds=60, count=7, limit=6
    )
    assert single_client.calls[0][0] == "consume_rate_limit"
    assert set(single_client.calls[0][1].keys()) == {"p_bucket_key", "p_window_seconds", "p_limit"}

    # Batch RPC: allowed.
    batch_ok_client = _FakeRpcClient(
        payload={"allowed": True, "denied_label": None, "current_count": None, "retry_after_seconds": 0}
    )
    batch_ok = SupabaseRateLimiter(Settings(mock_ai=True), client=batch_ok_client)
    dec_ok = batch_ok.consume_batch(_scan_checks("dev-123", 6, 20, 100))
    assert dec_ok == BatchRateLimitDecision(True, None, 0, None)
    assert batch_ok_client.calls[0][0] == "consume_rate_limit_batch"
    sent_checks = batch_ok_client.calls[0][1]["p_checks"]
    assert [c["label"] for c in sent_checks] == ["scan_global_day", "scan_dev_day", "scan_dev_min"]
    assert all("now" not in c for c in sent_checks)
    assert all("dev-123" not in c["bucket_key"] for c in sent_checks)

    # Batch RPC: denied clamps retry_after to matching window.
    batch_deny_client = _FakeRpcClient(
        payload={
            "allowed": False,
            "denied_label": "scan_dev_min",
            "current_count": 6,
            "retry_after_seconds": 99999,
        }
    )
    dec_deny = SupabaseRateLimiter(Settings(mock_ai=True), client=batch_deny_client).consume_batch(
        _scan_checks("dev-123", 6, 20, 100)
    )
    assert dec_deny == BatchRateLimitDecision(False, "scan_dev_min", 60, 6)

    # Fail closed on RPC exception, unknown denied_label, invalid allowed, negative count.
    for bad_client in (
        _FakeRpcClient(exc=RuntimeError("db down")),
        _FakeRpcClient(payload={"allowed": "yes"}),
        _FakeRpcClient(payload={"allowed": False, "denied_label": "unknown", "retry_after_seconds": 5}),
        _FakeRpcClient(payload={"allowed": False, "denied_label": "scan_dev_min", "current_count": -1, "retry_after_seconds": 5}),
    ):
        with pytest.raises(RateLimitUnavailableError):
            SupabaseRateLimiter(Settings(mock_ai=True), client=bad_client).consume_batch(
                _scan_checks("dev-123", 6, 20, 100)
            )


def test_register_rotation_and_right_to_left_proxy_hop_safety(tmp_path: Path) -> None:
    with _strict_client(tmp_path, rate_limit_register_per_ip_per_hour=2) as client:
        assert client.post("/api/devices/register", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 201
        assert client.post("/api/devices/register", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 201
        r3 = client.post("/api/devices/register", headers={"X-Forwarded-For": "3.3.3.3"})
        assert r3.status_code == 429 and int(r3.headers["Retry-After"]) >= 1

    with _strict_client(
        tmp_path / "proxy",
        rate_limit_register_per_ip_per_hour=1,
        rate_limit_trust_proxy_headers=True,
        rate_limit_trusted_proxy_hops=1,
    ) as client:
        assert client.post("/api/devices/register", headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.10"}).status_code == 201
        assert client.post("/api/devices/register", headers={"X-Forwarded-For": "9.9.9.9, 203.0.113.10"}).status_code == 429
        assert client.post("/api/devices/register", headers={"X-Forwarded-For": "1.2.3.4, 203.0.113.11"}).status_code == 201

    with _strict_client(tmp_path / "rot", rate_limit_rotate_per_device_per_hour=1) as client:
        dev = client.post("/api/devices/register").json()
        r1 = client.post("/api/devices/rotate", headers={"Authorization": f"Bearer {dev['device_token']}"})
        assert r1.status_code == 200
        r2 = client.post("/api/devices/rotate", headers={"Authorization": f"Bearer {r1.json()['device_token']}"})
        assert r2.status_code == 429 and int(r2.headers["Retry-After"]) >= 1


def test_api_scan_atomic_quotas_and_zero_ai_calls_on_denial(tmp_path: Path) -> None:
    page = _make_sharp_jpeg()
    with _strict_client(
        tmp_path,
        rate_limit_register_per_ip_per_hour=10,
        rate_limit_scan_per_device_per_min=5,
        rate_limit_scan_per_device_per_day=5,
        rate_limit_scan_global_per_day=2,
    ) as client:
        d1 = client.post("/api/devices/register").json()
        d2 = client.post("/api/devices/register").json()
        d3 = client.post("/api/devices/register").json()

        # Empty upload (400) consumes zero quotas.
        assert (
            client.post(
                "/api/scan",
                headers={"Authorization": f"Bearer {d1['device_token']}"},
                data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
            ).status_code
            == 400
        )
        assert _read_current_count(tmp_path / "kavach.db", "scan_dev_day", d1["device_id"]) == 0
        assert _read_current_count(tmp_path / "kavach.db", "scan_global_day", "all") == 0

        # Spoofed device_id (403) consumes zero quotas and runs zero AI.
        with (
            patch("app.main.extract_document", side_effect=AssertionError("must not run")),
            patch("app.main.synthesize_kannada", side_effect=AssertionError("must not run")),
        ):
            assert (
                client.post(
                    "/api/scan",
                    headers={"Authorization": f"Bearer {d1['device_token']}"},
                    data={
                        "device_id": d2["device_id"],
                        "doc_type": "shop_lease",
                        "business_profile": "udyam_micro",
                    },
                    files=[("files[]", ("p1.jpg", page, "image/jpeg"))],
                ).status_code
                == 403
            )

        # First two scans consume global cap (2).
        for dev in (d1, d2):
            assert (
                client.post(
                    "/api/scan",
                    headers={"Authorization": f"Bearer {dev['device_token']}"},
                    data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
                    files=[("files[]", ("p1.jpg", page, "image/jpeg"))],
                ).status_code
                == 200
            )

        # Third device hits global cap -> 429, ZERO personal quota consumed, ZERO AI calls.
        with (
            patch("app.main.extract_document", side_effect=AssertionError("must not call extractor")),
            patch("app.main.synthesize_kannada", side_effect=AssertionError("must not call tts")),
        ):
            r3 = client.post(
                "/api/scan",
                headers={"Authorization": f"Bearer {d3['device_token']}"},
                data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
                files=[("files[]", ("p1.jpg", page, "image/jpeg"))],
            )
        assert r3.status_code == 429 and "capacity" in r3.json()["detail"].lower()
        assert int(r3.headers["Retry-After"]) >= 1
        assert _read_current_count(tmp_path / "kavach.db", "scan_dev_day", d3["device_id"]) == 0
        assert _read_current_count(tmp_path / "kavach.db", "scan_dev_min", d3["device_id"]) == 0


def test_rate_limiter_outage_fails_closed_with_503(tmp_path: Path) -> None:
    page = _make_sharp_jpeg()
    with _strict_client(tmp_path, rate_limiter=_FailingLimiter()) as client:
        reg = client.post("/api/devices/register")
    assert reg.status_code == 503 and reg.headers.get("Retry-After") == "30"

    with _strict_client(tmp_path / "scan_outage") as setup_client:
        dev = setup_client.post("/api/devices/register").json()
        setup_client.app.state.rate_limiter = _FailingLimiter()
        with (
            patch("app.main.extract_document", side_effect=AssertionError("must not call extractor")),
            patch("app.main.synthesize_kannada", side_effect=AssertionError("must not call tts")),
        ):
            res = setup_client.post(
                "/api/scan",
                headers={"Authorization": f"Bearer {dev['device_token']}"},
                data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
                files=[("files[]", ("p1.jpg", page, "image/jpeg"))],
            )
    assert res.status_code == 503 and res.headers.get("Retry-After") == "30"
