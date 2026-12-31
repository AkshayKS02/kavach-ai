"""Offline tests for Phase 1A anonymous device bearer-token authentication."""

from __future__ import annotations

from contextlib import closing
import logging
from pathlib import Path
import sqlite3
import time
from types import SimpleNamespace
import uuid

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.auth import (
    build_local_media_signature,
    hash_device_token,
    is_well_formed_device_token,
)
from app.config import Settings, load_settings
from app.db import DeviceConflictError, LocalScanStore, SupabaseScanStore
from app.main import create_app


def _make_sharp_jpeg(width: int = 400, height: int = 500) -> bytes:
    img = np.full((height, width, 3), 236, dtype=np.uint8)
    cv2.rectangle(img, (16, 16), (width - 16, height - 16), (25, 25, 25), 3)
    cv2.putText(img, "RENT RS 25000", (32, 120), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (10, 10, 10), 2)
    cv2.putText(img, "DEPOSIT RS 200000", (32, 200), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (10, 10, 10), 2)
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return encoded.tobytes()


def _strict_client(tmp_path: Path, **overrides) -> tuple[TestClient, Settings]:
    settings = Settings(
        mock_ai=overrides.pop("mock_ai", True),
        gemini_api_key=None,
        sarvam_api_key=None,
        supabase_url=None,
        supabase_service_role_key=None,
        device_token_pepper=overrides.pop("device_token_pepper", "test-pepper-32-bytes-minimum-key!"),
        auth_require_device_token=overrides.pop("auth_require_device_token", True),
        allow_legacy_device_id=overrides.pop("allow_legacy_device_id", False),
        local_media_signing_secret=overrides.pop("local_media_signing_secret", "test-media-secret-key!"),
        local_db_path=tmp_path / "kavach.db",
        local_storage_dir=tmp_path / "storage",
        **overrides,
    )
    app = create_app(settings=settings)
    return TestClient(app), settings


def test_register_stores_only_hmac_hash_and_never_logs_raw_token(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    client, settings = _strict_client(tmp_path)
    with caplog.at_level(logging.INFO), client:
        res = client.post("/api/devices/register")
        assert res.status_code == 201
        assert res.headers["cache-control"] == "no-store"
        body = res.json()
        device_id = body["device_id"]
        raw_token = body["device_token"]
        assert body["token_type"] == "Bearer"
        assert uuid.UUID(device_id).version == 4
        assert is_well_formed_device_token(raw_token)

        # Raw token must NEVER appear in SQLite or logs.
        expected_hash = hash_device_token(raw_token, settings.device_token_pepper or "")
        with closing(sqlite3.connect(str(settings.local_db_path))) as conn:
            row = conn.execute(
                "select device_id, token_hash, revoked_at from devices where device_id = ?",
                (device_id,),
            ).fetchone()
        assert row is not None
        assert row[0] == device_id
        assert row[1] == expected_hash
        assert row[1] != raw_token
        assert row[2] is None
        assert raw_token not in caplog.text


def test_strict_auth_rejects_missing_malformed_unknown_and_revoked_tokens(tmp_path: Path) -> None:
    client, settings = _strict_client(tmp_path)
    jpg = _make_sharp_jpeg()
    with client:
        reg = client.post("/api/devices/register").json()
        valid_token = reg["device_token"]
        device_id = reg["device_id"]

        # Missing bearer token rejected on ALL protected routes (even with ?device_id=).
        assert client.post(
            "/api/legibility",
            files={"file": ("p.jpg", jpg, "image/jpeg")},
            data={"page_number": "1"},
        ).status_code == 401
        assert client.post(
            "/api/scan",
            data={"device_id": device_id, "doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).status_code == 401
        assert client.get("/api/scans", params={"device_id": device_id}).status_code == 401
        assert client.get(f"/api/scans/{uuid.uuid4()}", params={"device_id": device_id}).status_code == 401
        assert client.post("/api/devices/rotate").status_code == 401

        # Malformed and unknown bearer tokens return 401.
        for bad_header in ("Token abc", "Bearer short", f"Bearer {'x' * 43}"):
            res = client.get("/api/scans", headers={"Authorization": bad_header})
            assert res.status_code == 401
            assert res.headers.get("www-authenticate") == "Bearer"

        # Valid token succeeds on legibility.
        ok_leg = client.post(
            "/api/legibility",
            headers={"Authorization": f"Bearer {valid_token}"},
            files={"file": ("p.jpg", jpg, "image/jpeg")},
            data={"page_number": "1"},
        )
        assert ok_leg.status_code == 200

        # Revoked token immediately returns 401.
        assert client.app.state.store.revoke_device(device_id) is True
        assert client.get("/api/scans", headers={"Authorization": f"Bearer {valid_token}"}).status_code == 401


def test_cross_device_isolation_and_spoofed_device_id_rejection(tmp_path: Path) -> None:
    client, _settings = _strict_client(tmp_path)
    jpg = _make_sharp_jpeg()
    with client:
        dev_a = client.post("/api/devices/register").json()
        dev_b = client.post("/api/devices/register").json()
        hdr_a = {"Authorization": f"Bearer {dev_a['device_token']}"}
        hdr_b = {"Authorization": f"Bearer {dev_b['device_token']}"}

        # Device A scans without sending device_id form field.
        scan_res = client.post(
            "/api/scan",
            headers=hdr_a,
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro", "language": "en"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        )
        assert scan_res.status_code == 200
        scan = scan_res.json()
        assert scan["device_id"] == dev_a["device_id"]

        # Spoofed device_id mismatch rejected with 403 on write, list, and detail.
        assert client.post(
            "/api/scan",
            headers=hdr_a,
            data={"device_id": dev_b["device_id"], "doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).status_code == 403
        assert client.get("/api/scans", headers=hdr_a, params={"device_id": dev_b["device_id"]}).status_code == 403
        assert client.get(f"/api/scans/{scan['id']}", headers=hdr_a, params={"device_id": dev_b["device_id"]}).status_code == 403

        # Cross-device history is empty and detail returns 404.
        assert client.get("/api/scans", headers=hdr_b).json() == []
        assert client.get(f"/api/scans/{scan['id']}", headers=hdr_b).status_code == 404

        # Owner can read without sending ?device_id=.
        assert len(client.get("/api/scans", headers=hdr_a).json()) == 1
        assert client.get(f"/api/scans/{scan['id']}", headers=hdr_a).status_code == 200


def test_token_rotation_invalidates_old_token_and_preserves_history(tmp_path: Path) -> None:
    client, settings = _strict_client(tmp_path)
    jpg = _make_sharp_jpeg()
    with client:
        dev = client.post("/api/devices/register").json()
        old_token = dev["device_token"]
        device_id = dev["device_id"]
        old_hdr = {"Authorization": f"Bearer {old_token}"}

        scan_id = client.post(
            "/api/scan",
            headers=old_hdr,
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).json()["id"]

        rot_res = client.post("/api/devices/rotate", headers=old_hdr)
        assert rot_res.status_code == 200
        new_body = rot_res.json()
        new_token = new_body["device_token"]
        assert new_body["device_id"] == device_id
        assert new_token != old_token

        # Old token rejected immediately; new token accesses existing scan history.
        assert client.get("/api/scans", headers=old_hdr).status_code == 401
        new_hdr = {"Authorization": f"Bearer {new_token}"}
        listed = client.get("/api/scans", headers=new_hdr).json()
        assert [s["id"] for s in listed] == [scan_id]

        # Atomic compare-and-swap conflict check on stale token_hash.
        store = client.app.state.store
        stale_hash = hash_device_token(old_token, settings.device_token_pepper or "")
        with pytest.raises(DeviceConflictError):
            store.rotate_device_token(device_id, stale_hash, "0" * 64)


def test_rotation_db_failure_keeps_old_token_valid(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    client, _settings = _strict_client(tmp_path)
    with client:
        dev = client.post("/api/devices/register").json()
        hdr = {"Authorization": f"Bearer {dev['device_token']}"}

        # Touch store initialization before monkeypatching.
        client.get("/api/scans", headers=hdr)

        def _fail_rotate(*args, **kwargs):  # noqa: ANN002, ANN003
            from app.db import StorageError

            raise StorageError("simulated rotate DB outage")

        monkeypatch.setattr(client.app.state.store, "rotate_device_token", _fail_rotate)
        assert client.post("/api/devices/rotate", headers=hdr).status_code == 500
        # Old token remains valid after failed rotation.
        assert client.get("/api/scans", headers=hdr).status_code == 200


def test_local_media_signature_validation_and_expiry(tmp_path: Path) -> None:
    client, settings = _strict_client(tmp_path)
    jpg = _make_sharp_jpeg()
    with client:
        dev = client.post("/api/devices/register").json()
        hdr = {"Authorization": f"Bearer {dev['device_token']}"}
        report = client.post(
            "/api/scan",
            headers=hdr,
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).json()

        img_url = report["image_urls"][0].replace("http://testserver", "")
        assert "device_id=" not in img_url
        assert "exp=" in img_url and "sig=" in img_url
        assert client.get(img_url).status_code == 200

        # Tampered signature rejected.
        bad_sig = img_url[:-1] + ("0" if img_url[-1] != "0" else "1")
        assert client.get(bad_sig).status_code == 403

        # Expired signature rejected.
        base_path = img_url.split("?", 1)[0]
        key = base_path.replace("/api/media/scan-images/", "")
        exp, sig = build_local_media_signature(
            bucket="scan-images",
            key=key,
            ttl_seconds=1,
            secret=settings.local_media_signing_secret or "",
            now_ts=int(time.time()) - 120,
        )
        assert client.get(f"{base_path}?exp={exp}&sig={sig}").status_code == 403

        # Unsigned request without bearer token returns 401; legacy ?device_id= is ignored.
        assert client.get(f"{base_path}?device_id={dev['device_id']}").status_code == 401

        # Unsigned request WITH matching bearer token succeeds; other device returns 404.
        assert client.get(base_path, headers=hdr).status_code == 200
        dev_b = client.post("/api/devices/register").json()
        assert client.get(base_path, headers={"Authorization": f"Bearer {dev_b['device_token']}"}).status_code == 404


def test_auth_configuration_matrix_and_env_defaults(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("STORAGE_SIGNED_URL_TTL_SECONDS", raising=False)
    monkeypatch.delenv("AUTH_REQUIRE_DEVICE_TOKEN", raising=False)
    monkeypatch.delenv("ALLOW_LEGACY_DEVICE_ID", raising=False)
    defaults = load_settings()
    assert defaults.storage_signed_url_ttl_seconds == 1800
    assert defaults.auth_require_device_token is False
    assert defaults.allow_legacy_device_id is True

    # Dual mode: no header allows legacy ?device_id=, invalid header STILL fails 401.
    dual_client, _ = _strict_client(
        tmp_path / "dual",
        auth_require_device_token=False,
        allow_legacy_device_id=True,
    )
    with dual_client:
        assert dual_client.get("/api/scans", params={"device_id": "legacy-user"}).status_code == 200
        assert dual_client.get(
            "/api/scans",
            params={"device_id": "legacy-user"},
            headers={"Authorization": f"Bearer {'y' * 43}"},
        ).status_code == 401

    # allow_legacy_device_id=False alone also requires bearer auth.
    no_legacy_client, _ = _strict_client(
        tmp_path / "nolegacy",
        auth_require_device_token=False,
        allow_legacy_device_id=False,
    )
    with no_legacy_client:
        assert no_legacy_client.get("/api/scans", params={"device_id": "legacy-user"}).status_code == 401

    # Production (mock_ai=False) without DEVICE_TOKEN_PEPPER fails closed with 503.
    unconfigured_prod = Settings(
        mock_ai=False,
        device_token_pepper=None,
        auth_require_device_token=True,
        allow_legacy_device_id=False,
        local_db_path=tmp_path / "prod" / "kavach.db",
        local_storage_dir=tmp_path / "prod" / "storage",
    )
    with TestClient(create_app(settings=unconfigured_prod)) as prod_client:
        assert prod_client.post("/api/devices/register").status_code == 503


def test_local_store_duplicate_registration_and_supabase_device_methods(tmp_path: Path) -> None:
    local = LocalScanStore(tmp_path / "dup.db", tmp_path / "dup_storage")
    local.register_device("dev-1", "a" * 64)
    with pytest.raises(DeviceConflictError):
        local.register_device("dev-1", "b" * 64)
    with pytest.raises(DeviceConflictError):
        local.register_device("dev-2", "a" * 64)

    # SupabaseScanStore unit checks for register, lookup, atomic CAS rotate, revoke.
    rows: list[dict[str, object]] = []

    class _FakeTable:
        def __init__(self) -> None:
            self._op = ""
            self._payload: dict[str, object] = {}
            self._eq: dict[str, object] = {}
            self._is_null: list[str] = []

        def insert(self, row: dict[str, object]) -> "_FakeTable":
            self._op = "insert"
            self._payload = dict(row)
            return self

        def select(self, _cols: str) -> "_FakeTable":
            self._op = "select"
            return self

        def update(self, patch: dict[str, object]) -> "_FakeTable":
            self._op = "update"
            self._payload = dict(patch)
            return self

        def eq(self, key: str, val: object) -> "_FakeTable":
            self._eq[key] = val
            return self

        def is_(self, key: str, val: str) -> "_FakeTable":
            if val == "null":
                self._is_null.append(key)
            return self

        def limit(self, _n: int) -> "_FakeTable":
            return self

        def execute(self) -> SimpleNamespace:
            if self._op == "insert":
                if any(
                    r["device_id"] == self._payload["device_id"]
                    or r["token_hash"] == self._payload["token_hash"]
                    for r in rows
                ):
                    raise RuntimeError("duplicate key value violates unique constraint 23505")
                rows.append(self._payload)
                return SimpleNamespace(data=[self._payload])
            matched = [
                r
                for r in rows
                if all(r.get(k) == v for k, v in self._eq.items())
                and all(r.get(k) is None for k in self._is_null)
            ]
            if self._op == "update":
                for r in matched:
                    r.update(self._payload)
                return SimpleNamespace(data=[dict(r) for r in matched])
            return SimpleNamespace(data=[dict(r) for r in matched])

    store = object.__new__(SupabaseScanStore)
    store._client = type("_C", (), {"table": lambda _self, _name: _FakeTable()})()
    store._signed_url_ttl = 1800

    rec = store.register_device("supa-1", "1" * 64)
    assert rec.device_id == "supa-1"
    with pytest.raises(DeviceConflictError):
        store.register_device("supa-1", "2" * 64)
    assert store.get_device_by_token_hash("1" * 64) is not None
    rotated = store.rotate_device_token("supa-1", "1" * 64, "3" * 64)
    assert rotated.token_hash == "3" * 64
    with pytest.raises(DeviceConflictError):
        store.rotate_device_token("supa-1", "1" * 64, "4" * 64)
    assert store.revoke_device("supa-1") is True
    assert store.revoke_device("supa-1") is False


def test_existing_legacy_scan_history_preserved(tmp_path: Path) -> None:
    # Seed a legacy scan before enabling strict auth; verify data remains intact in DB.
    legacy_client, settings = _strict_client(
        tmp_path,
        auth_require_device_token=False,
        allow_legacy_device_id=True,
    )
    jpg = _make_sharp_jpeg()
    with legacy_client:
        created = legacy_client.post(
            "/api/scan",
            data={"device_id": "pre-auth-device", "doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).json()
        assert len(legacy_client.get("/api/scans", params={"device_id": "pre-auth-device"}).json()) == 1

    # Re-open same SQLite DB in strict mode: legacy row stays preserved, not readable without token.
    strict_settings = Settings(
        mock_ai=True,
        device_token_pepper=settings.device_token_pepper,
        auth_require_device_token=True,
        allow_legacy_device_id=False,
        local_db_path=settings.local_db_path,
        local_storage_dir=settings.local_storage_dir,
    )
    with TestClient(create_app(settings=strict_settings)) as strict_client:
        assert strict_client.get("/api/scans", params={"device_id": "pre-auth-device"}).status_code == 401
        with closing(sqlite3.connect(str(settings.local_db_path))) as conn:
            row = conn.execute("select id, device_id from scans where id = ?", (created["id"],)).fetchone()
        assert row == (created["id"], "pre-auth-device")


# ---------------------------------------------------------------------------
# Post-Independent-Review Hardening Tests (F-1, F-2, F-3, F-6)
# ---------------------------------------------------------------------------

def test_f1_domain_separated_media_signing_key(tmp_path: Path) -> None:
    from app.auth import derive_media_signing_secret, verify_local_media_signature

    pepper = "p" * 40
    # Derived key differs from raw pepper when LOCAL_MEDIA_SIGNING_SECRET is unset.
    app_derived = create_app(
        settings=Settings(
            mock_ai=True,
            device_token_pepper=pepper,
            local_media_signing_secret=None,
            auth_require_device_token=True,
            allow_legacy_device_id=False,
            local_db_path=tmp_path / "derived" / "kavach.db",
            local_storage_dir=tmp_path / "derived" / "storage",
        )
    )
    assert app_derived.state.media_signing_secret == derive_media_signing_secret(pepper)
    assert app_derived.state.media_signing_secret != pepper

    # Explicit LOCAL_MEDIA_SIGNING_SECRET takes precedence.
    explicit_secret = "explicit-media-secret-value-123456"
    app_explicit = create_app(
        settings=Settings(
            mock_ai=True,
            device_token_pepper=pepper,
            local_media_signing_secret=explicit_secret,
            auth_require_device_token=True,
            allow_legacy_device_id=False,
            local_db_path=tmp_path / "explicit" / "kavach.db",
            local_storage_dir=tmp_path / "explicit" / "storage",
        )
    )
    assert app_explicit.state.media_signing_secret == explicit_secret

    # Signature forged using raw DEVICE_TOKEN_PEPPER must be rejected with 403.
    jpg = _make_sharp_jpeg()
    with TestClient(app_derived) as client:
        dev = client.post("/api/devices/register").json()
        hdr = {"Authorization": f"Bearer {dev['device_token']}"}
        report = client.post(
            "/api/scan",
            headers=hdr,
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).json()
        img_url = report["image_urls"][0].replace("http://testserver", "")
        assert client.get(img_url).status_code == 200

        base_path = img_url.split("?", 1)[0]
        key = base_path.replace("/api/media/scan-images/", "")
        forged_exp, forged_sig = build_local_media_signature(
            bucket="scan-images",
            key=key,
            ttl_seconds=600,
            secret=pepper,
        )
        assert client.get(f"{base_path}?exp={forged_exp}&sig={forged_sig}").status_code == 403
        owner, scan_id, filename = key.split("/")
        assert verify_local_media_signature(
            "scan-images",
            owner,
            scan_id,
            filename,
            forged_exp,
            forged_sig,
            app_derived.state.media_signing_secret,
        ) is False


def test_f2_token_pepper_validation_and_change_invalidation(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Missing pepper in live mode -> 503.
    with TestClient(
        create_app(
            settings=Settings(
                mock_ai=False,
                device_token_pepper=None,
                auth_require_device_token=True,
                allow_legacy_device_id=False,
                local_db_path=tmp_path / "m" / "kavach.db",
                local_storage_dir=tmp_path / "m" / "storage",
            )
        )
    ) as client_missing:
        assert client_missing.post("/api/devices/register").status_code == 503

    # Short pepper (31 UTF-8 bytes) in live mode -> 503.
    with TestClient(
        create_app(
            settings=Settings(
                mock_ai=False,
                device_token_pepper="x" * 31,
                auth_require_device_token=True,
                allow_legacy_device_id=False,
                local_db_path=tmp_path / "s" / "kavach.db",
                local_storage_dir=tmp_path / "s" / "storage",
            )
        )
    ) as client_short:
        assert client_short.post("/api/devices/register").status_code == 503

    # Exactly 32-byte pepper in live mode -> 201.
    exact_32 = "k" * 32
    db_32 = tmp_path / "ok32" / "kavach.db"
    st_32 = tmp_path / "ok32" / "storage"
    with TestClient(
        create_app(
            settings=Settings(
                mock_ai=False,
                device_token_pepper=exact_32,
                auth_require_device_token=True,
                allow_legacy_device_id=False,
                local_db_path=db_32,
                local_storage_dir=st_32,
            )
        )
    ) as client_32:
        reg_32 = client_32.post("/api/devices/register")
        assert reg_32.status_code == 201
        tok_32 = reg_32.json()["device_token"]

    # Pepper change cleanly invalidates previously issued tokens (401).
    with TestClient(
        create_app(
            settings=Settings(
                mock_ai=False,
                device_token_pepper="z" * 64,
                auth_require_device_token=True,
                allow_legacy_device_id=False,
                local_db_path=db_32,
                local_storage_dir=st_32,
            )
        )
    ) as client_rotated_pepper:
        assert client_rotated_pepper.get(
            "/api/scans", headers={"Authorization": f"Bearer {tok_32}"}
        ).status_code == 401
        assert client_rotated_pepper.post("/api/devices/register").status_code == 201

    # Local mock mode without pepper warns ONCE per startup and never leaks ephemeral value.
    with caplog.at_level(logging.WARNING, logger="app.main"):
        caplog.clear()
        mock_app = create_app(
            settings=Settings(
                mock_ai=True,
                device_token_pepper=None,
                auth_require_device_token=True,
                allow_legacy_device_id=False,
                local_db_path=tmp_path / "ephem" / "kavach.db",
                local_storage_dir=tmp_path / "ephem" / "storage",
            )
        )
        warnings = [r for r in caplog.records if "ephemeral per-startup pepper" in r.message]
        assert len(warnings) == 1
        assert mock_app.state.ephemeral_pepper not in caplog.text
        with TestClient(mock_app) as mock_client:
            assert mock_client.post("/api/devices/register").status_code == 201


def test_f3_media_signature_rejects_malformed_keys_and_segments() -> None:
    from app.auth import sign_local_media_params, verify_local_media_signature

    secret = "s" * 32
    # Valid 3-segment key succeeds.
    exp, sig = build_local_media_signature(
        "scan-images", "dev-1/scan-1/page-1.jpg", 300, secret, now_ts=1_000_000
    )
    assert verify_local_media_signature(
        "scan-images", "dev-1", "scan-1", "page-1.jpg", exp, sig, secret, now_ts=1_000_100
    ) is True

    # Wrong segment count.
    for bad_key in ("dev-1/scan-1", "dev-1/scan-1/a/page-1.jpg", "single", ""):
        with pytest.raises(ValueError):
            build_local_media_signature("scan-images", bad_key, 300, secret)

    # Colon, slash, backslash, and dot-dot traversal segments rejected.
    for bad_seg in ("dev:1", "dev/1", "dev\\1", "..", "a..b", "."):
        with pytest.raises(ValueError):
            sign_local_media_params("scan-images", bad_seg, "scan-1", "page-1.jpg", exp, secret)
        assert verify_local_media_signature(
            "scan-images", bad_seg, "scan-1", "page-1.jpg", exp, sig, secret, now_ts=1_000_100
        ) is False


def test_f6a_concurrent_rotation_allows_exactly_one_winner(tmp_path: Path) -> None:
    from concurrent.futures import ThreadPoolExecutor
    import threading

    client, settings = _strict_client(tmp_path)
    with client:
        dev = client.post("/api/devices/register").json()
        old_token = dev["device_token"]
        device_id = dev["device_id"]
        hdr = {"Authorization": f"Bearer {old_token}"}
        barrier = threading.Barrier(2)

        def _attempt_rotate(_idx: int):  # noqa: ANN202
            barrier.wait(timeout=5)
            return client.post("/api/devices/rotate", headers=hdr)

        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(_attempt_rotate, (0, 1)))

        statuses = sorted(r.status_code for r in responses)
        assert statuses[0] == 200
        assert statuses[1] in (401, 409)

        winner_token = next(r.json()["device_token"] for r in responses if r.status_code == 200)
        assert winner_token != old_token
        assert client.get("/api/scans", headers=hdr).status_code == 401
        assert client.get(
            "/api/scans", headers={"Authorization": f"Bearer {winner_token}"}
        ).status_code == 200

        with closing(sqlite3.connect(str(settings.local_db_path))) as conn:
            count = conn.execute(
                "select count(*) from devices where device_id = ?", (device_id,)
            ).fetchone()[0]
        assert count == 1


def test_f6b_media_signature_field_substitution_and_f6c_encoded_traversal(tmp_path: Path) -> None:
    from app.auth import verify_local_media_signature

    secret = "media-secret-for-sub-tests-123456"
    now_ts = int(time.time())
    exp, sig = build_local_media_signature(
        "scan-images", "owner-a/scan-1/page-1.jpg", 600, secret, now_ts=now_ts
    )

    # Every single field mutation must fail verification.
    assert verify_local_media_signature("kannada-audio", "owner-a", "scan-1", "page-1.jpg", exp, sig, secret, now_ts=now_ts) is False
    assert verify_local_media_signature("scan-images", "owner-b", "scan-1", "page-1.jpg", exp, sig, secret, now_ts=now_ts) is False
    assert verify_local_media_signature("scan-images", "owner-a", "scan-2", "page-1.jpg", exp, sig, secret, now_ts=now_ts) is False
    assert verify_local_media_signature("scan-images", "owner-a", "scan-1", "page-2.jpg", exp, sig, secret, now_ts=now_ts) is False
    assert verify_local_media_signature("scan-images", "owner-a", "scan-1", "page-1.jpg", exp + 1, sig, secret, now_ts=now_ts) is False
    assert verify_local_media_signature("scan-images", "owner-a", "scan-1", "page-1.jpg", exp - 1, sig, secret, now_ts=now_ts) is False

    # Encoded path traversal attempts on HTTP endpoint cannot escape media bucket.
    client, _settings = _strict_client(tmp_path, local_media_signing_secret=secret)
    with client:
        for bad_path in (
            f"/api/media/scan-images/%2e%2e/scan-1/page-1.jpg?exp={exp}&sig={sig}",
            f"/api/media/scan-images/%2E%2E/scan-1/page-1.jpg?exp={exp}&sig={sig}",
            f"/api/media/scan-images/owner-a%2F..%2Fother/scan-1/page-1.jpg?exp={exp}&sig={sig}",
            f"/api/media/scan-images/owner-a/scan-1/%2e%2e%2fkavach.db?exp={exp}&sig={sig}",
        ):
            assert client.get(bad_path).status_code in (400, 403, 404)


def test_f6d_authorization_header_edge_cases_and_f6e_error_leakage(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    pepper = "edge-case-pepper-value-32-bytes-ok!"
    media_secret = "edge-case-media-secret-32-bytes-ok!"
    client, _settings = _strict_client(
        tmp_path,
        device_token_pepper=pepper,
        local_media_signing_secret=media_secret,
        auth_require_device_token=False,
        allow_legacy_device_id=True,
    )
    with caplog.at_level(logging.INFO), client:
        reg = client.post("/api/devices/register").json()
        tok = reg["device_token"]
        tok_hash = hash_device_token(tok, pepper)
        jpg = _make_sharp_jpeg()
        report = client.post(
            "/api/scan",
            headers={"Authorization": f"Bearer {tok}"},
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro"},
            files=[("files[]", ("p.jpg", jpg, "image/jpeg"))],
        ).json()
        img_url = report["image_urls"][0].replace("http://testserver", "")
        sig_value = img_url.split("sig=", 1)[1]

        # Valid mixed-case scheme and multiple spaces after Bearer work.
        assert client.get("/api/scans", headers={"Authorization": f"bEaReR   {tok}"}).status_code == 200

        # Invalid headers MUST return 401 even in dual mode with ?device_id= supplied.
        bad_headers = [
            "",
            '""',
            "Bearer",
            "Bearer ",
            f"Bearer {tok} extra",
            f"Bearer {'bad!char' * 6}",
            f"Basic {tok}",
        ]
        for bad_hdr in bad_headers:
            res = client.get(
                "/api/scans",
                params={"device_id": "legacy-user"},
                headers={"Authorization": bad_hdr},
            )
            assert res.status_code == 401, f"Expected 401 for Authorization={bad_hdr!r}"
            body = res.text
            assert tok not in body
            assert tok_hash not in body
            assert pepper not in body
            assert sig_value not in body

        # Missing Authorization header in strict mode rejects and leaks nothing.
        strict_client, _ = _strict_client(
            tmp_path / "strict_leak",
            device_token_pepper=pepper,
            local_media_signing_secret=media_secret,
            auth_require_device_token=True,
            allow_legacy_device_id=False,
        )
        with strict_client:
            res_missing = strict_client.get("/api/scans")
            assert res_missing.status_code == 401
            assert pepper not in res_missing.text
            assert tok not in res_missing.text

        # Tampered signature 403 does not echo signature or pepper.
        tampered = img_url[:-1] + ("a" if img_url[-1] != "a" else "b")
        res_403 = client.get(tampered)
        assert res_403.status_code == 403
        assert sig_value not in res_403.text
        assert media_secret not in res_403.text
        assert pepper not in res_403.text

        # Logs never contain secrets.
        assert tok not in caplog.text
        assert tok_hash not in caplog.text
        assert pepper not in caplog.text
        assert media_secret not in caplog.text
        assert sig_value not in caplog.text


def test_live_mode_short_pepper_does_not_derive_media_signing_key(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    short_pepper = "short-pepper-only-25bytes"
    assert len(short_pepper.encode("utf-8")) < 32

    with caplog.at_level(logging.INFO):
        live_app = create_app(
            settings=Settings(
                mock_ai=False,
                device_token_pepper=short_pepper,
                local_media_signing_secret=None,
                auth_require_device_token=False,
                allow_legacy_device_id=True,
                local_db_path=tmp_path / "short_live" / "kavach.db",
                local_storage_dir=tmp_path / "short_live" / "storage",
            )
        )
    assert live_app.state.media_signing_secret is None
    assert short_pepper not in caplog.text

    # Signed media requests fail closed (503) rather than deriving from a weak pepper.
    exp, sig = build_local_media_signature(
        "scan-images", "dev-1/scan-1/page-1.jpg", 300, short_pepper
    )
    with TestClient(live_app) as client:
        res = client.get(f"/api/media/scan-images/dev-1/scan-1/page-1.jpg?exp={exp}&sig={sig}")
        assert res.status_code == 503
        assert short_pepper not in res.text
        assert sig not in res.text
        reg = client.post("/api/devices/register")
        assert reg.status_code == 503
        assert short_pepper not in reg.text

    # Explicit LOCAL_MEDIA_SIGNING_SECRET still takes precedence even when pepper is short.
    explicit_secret = "explicit-media-secret-value-over-32-bytes!"
    app_explicit = create_app(
        settings=Settings(
            mock_ai=False,
            device_token_pepper=short_pepper,
            local_media_signing_secret=explicit_secret,
            auth_require_device_token=True,
            allow_legacy_device_id=False,
            local_db_path=tmp_path / "short_explicit" / "kavach.db",
            local_storage_dir=tmp_path / "short_explicit" / "storage",
        )
    )
    assert app_explicit.state.media_signing_secret == explicit_secret

