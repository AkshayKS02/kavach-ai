"""Offline tests for Phase 1I.1 closed-beta hardening.

Covers:
- Structured logging idempotency & secret/URL/key redaction.
- Sanitized Gemini upstream status code (`code` / `status`) error logging.
- Owner-authorized DELETE /api/scans/{scan_id} (cross-device denial, blob cleanup,
  missing blob idempotency, partial storage failure, unowned key protection,
  repeated deletion 404, mandatory bearer auth even in legacy mode).
- Owner-authorized DELETE /api/devices/me (revocation, token invalidation,
  isolation from other devices, purge_data=false, partial cleanup 202).
- 90-day retention cutoff boundaries, dry-run non-PII audit output, live purge,
  and CLI confirmation gate.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
import logging
from pathlib import Path
import sqlite3
import sys
import types as py_types
import uuid

import cv2
from fastapi.testclient import TestClient
import numpy as np
import pytest

from app.config import Settings
from app.db import LocalScanStore, SupabaseScanStore, is_owned_storage_key
from app.extractor import ExtractionError, ImageInput, extract_document
from app.logging_utils import (
    configure_logging,
    format_gemini_error_context,
    redact_sensitive_text,
)
from app.main import create_app
from app.retention import (
    PURGE_CONFIRMATION_TOKEN,
    compute_retention_cutoff,
    is_scan_expired,
    purge_expired_scans,
)
from app.schemas import DocType

_BACKEND_SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(_BACKEND_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_SCRIPTS_DIR))

import purge_expired_scans as purge_cli  # noqa: E402


def _sharp_jpeg() -> bytes:
    img = np.full((600, 480, 3), 240, dtype=np.uint8)
    cv2.rectangle(img, (20, 20), (460, 580), (20, 20, 20), 2)
    for y in range(60, 540, 36):
        cv2.putText(img, "RENT RS 25000 DEPOSIT 250000", (35, y), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (15, 15, 15), 2)
    ok, enc = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 90])
    assert ok
    return enc.tobytes()


def _make_client(tmp_path: Path, **overrides) -> TestClient:
    settings = Settings(
        mock_ai=overrides.pop("mock_ai", True),
        supabase_url=None,
        supabase_service_role_key=None,
        local_db_path=tmp_path / "kavach.db",
        local_storage_dir=tmp_path / "storage",
        auth_require_device_token=overrides.pop("auth_require_device_token", True),
        allow_legacy_device_id=overrides.pop("allow_legacy_device_id", False),
        device_token_pepper=overrides.pop("device_token_pepper", "p" * 40),
        **overrides,
    )
    return TestClient(create_app(settings=settings))


def _register_device(client: TestClient) -> tuple[str, dict[str, str]]:
    res = client.post("/api/devices/register")
    assert res.status_code == 201
    body = res.json()
    return body["device_id"], {"Authorization": f"Bearer {body['device_token']}"}


def _create_scan(client: TestClient, headers: dict[str, str]) -> str:
    res = client.post(
        "/api/scan",
        headers=headers,
        data={"doc_type": "shop_lease", "business_profile": "udyam_micro", "language": "kn"},
        files=[("files[]", ("page1.jpg", _sharp_jpeg(), "image/jpeg"))],
    )
    assert res.status_code == 200
    return res.json()["id"]


# ---------------------------------------------------------------------------
# 1. Structured logging & secret redaction
# ---------------------------------------------------------------------------
def test_configure_logging_avoids_duplicate_handlers() -> None:
    app_logger = logging.getLogger("app")
    orig_handlers = list(app_logger.handlers)
    orig_propagate = app_logger.propagate
    orig_level = app_logger.level
    try:
        app_logger.handlers.clear()
        configure_logging("INFO")
        count_first = len([h for h in app_logger.handlers if getattr(h, "_kavach_structured_handler", False)])
        configure_logging("INFO")
        count_second = len([h for h in app_logger.handlers if getattr(h, "_kavach_structured_handler", False)])
        assert count_first == count_second
        assert count_first <= 1
        assert app_logger.level == logging.INFO
    finally:
        app_logger.handlers = orig_handlers
        app_logger.propagate = orig_propagate
        app_logger.level = orig_level


def test_redact_sensitive_text_and_gemini_error_context() -> None:
    fake_api_key = "AIzaSyFAKEKEY1234567890ABCDEFGHIJ"
    fake_bearer = "tok_secret_value_1234567890abcdef"
    raw = (
        f"Upstream error key={fake_api_key} Authorization: Bearer {fake_bearer} "
        "url=https://proj.supabase.co/storage/v1/object/sign/scan-images/a.jpg?token=SECRET_SIG&exp=999 "
        "api_key=MY_SECRET_PARAM"
    )
    redacted = redact_sensitive_text(raw, secrets=(fake_api_key,), max_chars=400)
    assert fake_api_key not in redacted
    assert fake_bearer not in redacted
    assert "SECRET_SIG" not in redacted
    assert "MY_SECRET_PARAM" not in redacted
    assert "<REDACTED>" in redacted

    class FakeServerError(Exception):
        code = 503
        status = "UNAVAILABLE"
        message = f"Model overloaded for key={fake_api_key}"

    ctx = format_gemini_error_context(FakeServerError(), api_key=fake_api_key)
    assert ctx["exc_type"] == "FakeServerError"
    assert ctx["code"] == 503
    assert ctx["status"] == "UNAVAILABLE"
    assert fake_api_key not in str(ctx["message"])


def test_extractor_logs_sanitized_status_code_on_gemini_failure(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    fake_key = "AIzaSyTESTSECRETKEY0000111122223333"

    class FakeServerError(RuntimeError):
        code = 503
        status = "UNAVAILABLE"
        message = f"Temporary outage api_key={fake_key}"

    class FakeModels:
        def generate_content(self, **_kwargs):
            raise FakeServerError("should not expose raw body")

    class FakeClient:
        def __init__(self, **_kwargs):
            self.models = FakeModels()

    fake_types = py_types.SimpleNamespace(
        HttpOptions=lambda **kw: kw,
        Part=py_types.SimpleNamespace(from_bytes=lambda **kw: kw),
        GenerateContentConfig=lambda **kw: kw,
    )
    fake_genai = py_types.SimpleNamespace(Client=FakeClient, types=fake_types)
    fake_google = py_types.SimpleNamespace(genai=fake_genai)
    monkeypatch.setitem(sys.modules, "google", fake_google)
    monkeypatch.setitem(sys.modules, "google.genai", fake_genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", fake_types)

    settings = Settings(mock_ai=False, gemini_api_key=fake_key, gemini_model="gemini-3.5-flash-lite")
    with caplog.at_level(logging.ERROR, logger="app.extractor"):
        with pytest.raises(ExtractionError, match="Document extraction failed"):
            extract_document(
                [ImageInput(data=_sharp_jpeg(), content_type="image/jpeg", page_number=1)],
                doc_type=DocType.SHOP_LEASE,
                settings=settings,
            )

    text = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "FakeServerError" in text
    assert "code=503" in text
    assert "status=UNAVAILABLE" in text
    assert fake_key not in text


# ---------------------------------------------------------------------------
# 2. DELETE /api/scans/{scan_id}
# ---------------------------------------------------------------------------
def test_delete_scan_enforces_auth_ownership_and_cleanup(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        _dev_b, hdr_b = _register_device(client)
        scan_a = _create_scan(client, hdr_a)

        storage_root = tmp_path / "storage"
        blobs_before = list(storage_root.rglob("*.*"))
        assert len(blobs_before) >= 2  # image + audio summary (+ mock finding audio)

        # Unauthenticated denied.
        assert client.delete(f"/api/scans/{scan_a}").status_code == 401
        # Cross-device denied with 404; row and blobs remain untouched.
        assert client.delete(f"/api/scans/{scan_a}", headers=hdr_b).status_code == 404
        assert client.get(f"/api/scans/{scan_a}", headers=hdr_a).status_code == 200
        assert len(list(storage_root.rglob("*.*"))) == len(blobs_before)

        # Owner delete removes row and all blobs.
        res = client.delete(f"/api/scans/{scan_a}", headers=hdr_a)
        assert res.status_code == 200
        body = res.json()
        assert body["deleted"] is True
        assert body["scan_id"] == scan_a
        assert body["deleted_blobs"] == len(blobs_before)
        assert list(storage_root.rglob("*.*")) == []
        assert client.get(f"/api/scans/{scan_a}", headers=hdr_a).status_code == 404

        # Repeated deletion safely returns 404.
        assert client.delete(f"/api/scans/{scan_a}", headers=hdr_a).status_code == 404


def test_delete_scan_requires_bearer_even_in_legacy_mode(tmp_path: Path) -> None:
    with _make_client(tmp_path, auth_require_device_token=False, allow_legacy_device_id=True) as client:
        dev_a, hdr_a = _register_device(client)
        scan_a = _create_scan(client, hdr_a)
        res = client.delete(f"/api/scans/{scan_a}?device_id={dev_a}")
        assert res.status_code == 401


def test_delete_scan_handles_missing_blobs_idempotently(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        _dev, hdr = _register_device(client)
        scan_id = _create_scan(client, hdr)
        for p in (tmp_path / "storage").rglob("*.*"):
            p.unlink()
        res = client.delete(f"/api/scans/{scan_id}", headers=hdr)
        assert res.status_code == 200
        assert res.json()["deleted"] is True
        assert res.json()["deleted_blobs"] == 0


def test_delete_scan_partial_storage_failure_preserves_row_for_retry(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _make_client(tmp_path) as client:
        _dev, hdr = _register_device(client)
        scan_id = _create_scan(client, hdr)
        files = sorted((tmp_path / "storage").rglob("*.*"))
        assert len(files) >= 2
        fail_target = files[-1]

        real_unlink = Path.unlink
        fail_once = {"armed": True}

        def _flaky_unlink(self: Path, *args, **kwargs):
            if fail_once["armed"] and self == fail_target:
                fail_once["armed"] = False
                raise OSError("Simulated disk error")
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", _flaky_unlink)

        # First delete fails explicitly with 502 and preserves DB row.
        res1 = client.delete(f"/api/scans/{scan_id}", headers=hdr)
        assert res1.status_code == 502
        assert client.get(f"/api/scans/{scan_id}", headers=hdr).status_code == 200

        # Retry succeeds and finishes removing remaining blob + DB row.
        res2 = client.delete(f"/api/scans/{scan_id}", headers=hdr)
        assert res2.status_code == 200
        assert list((tmp_path / "storage").rglob("*.*")) == []
        assert client.get(f"/api/scans/{scan_id}", headers=hdr).status_code == 404


def test_delete_scan_never_deletes_unowned_injected_storage_key(tmp_path: Path) -> None:
    store = LocalScanStore(tmp_path / "kavach.db", tmp_path / "storage")
    assert is_owned_storage_key("devA/scan1/page-1.jpg", "devA", "scan1") is True
    assert is_owned_storage_key("devB/scan1/page-1.jpg", "devA", "scan1") is False
    assert is_owned_storage_key("devA/../devB/page-1.jpg", "devA", "scan1") is False

    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        dev_b, hdr_b = _register_device(client)
        scan_a = _create_scan(client, hdr_a)
        scan_b = _create_scan(client, hdr_b)

        # Simulate corrupted image_urls referencing dev_b's object key.
        victim = next((tmp_path / "storage" / "scan-images" / dev_b / scan_b).glob("*.*"))
        victim_key = f"{dev_b}/{scan_b}/{victim.name}"
        conn = sqlite3.connect(str(tmp_path / "kavach.db"))
        row = conn.execute("select image_urls from scans where id = ?", (scan_a,)).fetchone()
        keys = json.loads(row[0])
        keys.append(victim_key)
        conn.execute("update scans set image_urls = ? where id = ?", (json.dumps(keys), scan_a))
        conn.commit()
        conn.close()

        res = client.delete(f"/api/scans/{scan_a}", headers=hdr_a)
        assert res.status_code == 200
        assert victim.exists()  # Victim device's file must remain untouched!
        assert store.get_scan(scan_b, dev_b) is not None


def test_supabase_delete_scan_partial_failure_keeps_db_row() -> None:
    scan_id = str(uuid.uuid4())
    dev_id = "dev-sb-test"
    deleted_db = {"called": False}

    class FakeStorageBucket:
        def __init__(self, bucket: str):
            self.bucket = bucket

        def remove(self, keys: list[str]):
            if self.bucket == "kannada-audio":
                raise RuntimeError("transient storage 503")
            return [{"name": k} for k in keys]

    class FakeTable:
        def __init__(self, op: str = ""):
            self._op = op

        def select(self, *_a):
            return FakeTable("select")

        def delete(self):
            return FakeTable("delete")

        def eq(self, *_a):
            return self

        def execute(self):
            if self._op == "select":
                return py_types.SimpleNamespace(
                    data=[
                        {
                            "id": scan_id,
                            "device_id": dev_id,
                            "image_urls": [f"{dev_id}/{scan_id}/page-1.jpg"],
                            "audio_summary_url": f"{dev_id}/{scan_id}/summary-kn.wav",
                            "findings": [],
                        }
                    ]
                )
            deleted_db["called"] = True
            return py_types.SimpleNamespace(data=[{"id": scan_id}])

    fake_client = py_types.SimpleNamespace(
        storage=py_types.SimpleNamespace(from_=lambda b: FakeStorageBucket(b)),
        table=lambda _t: FakeTable(),
    )
    store = SupabaseScanStore.__new__(SupabaseScanStore)
    store._client = fake_client
    store._signed_url_ttl = 1800

    with pytest.raises(Exception, match="Partial storage cleanup failure"):
        store.delete_scan(scan_id, dev_id)
    assert deleted_db["called"] is False


# ---------------------------------------------------------------------------
# 3. DELETE /api/devices/me
# ---------------------------------------------------------------------------
def test_delete_device_revokes_token_and_isolates_other_devices(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        dev_b, hdr_b = _register_device(client)
        scan_a1 = _create_scan(client, hdr_a)
        scan_b1 = _create_scan(client, hdr_b)

        res = client.delete("/api/devices/me", headers=hdr_a)
        assert res.status_code == 200
        assert res.json() == {
            "status": "revoked",
            "device_revoked": True,
            "deleted_scans": 1,
            "failed_scans": 0,
        }

        # Revoked token cannot be reused anywhere.
        assert client.get("/api/scans", headers=hdr_a).status_code == 401
        assert client.get(f"/api/scans/{scan_a1}", headers=hdr_a).status_code == 401
        assert client.delete(f"/api/scans/{scan_a1}", headers=hdr_a).status_code == 401
        assert client.delete("/api/devices/me", headers=hdr_a).status_code == 401
        assert client.post("/api/devices/rotate", headers=hdr_a).status_code == 401

        # Other device completely unaffected.
        assert client.get(f"/api/scans/{scan_b1}", headers=hdr_b).status_code == 200
        assert len(client.get("/api/scans", headers=hdr_b).json()) == 1


def test_delete_device_purge_false_only_revokes(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        scan_a = _create_scan(client, hdr_a)

        res = client.delete("/api/devices/me?purge_data=false", headers=hdr_a)
        assert res.status_code == 200
        assert res.json()["device_revoked"] is True
        assert res.json()["deleted_scans"] == 0
        assert client.get("/api/scans", headers=hdr_a).status_code == 401

        # Row remains stored for operator audit/retention.
        store = LocalScanStore(tmp_path / "kavach.db", tmp_path / "storage")
        assert store.get_scan(scan_a, dev_a) is not None


def test_delete_device_partial_cleanup_returns_202(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    with _make_client(tmp_path) as client:
        _dev_a, hdr_a = _register_device(client)
        _create_scan(client, hdr_a)
        target = next((tmp_path / "storage").rglob("*.*"))
        real_unlink = Path.unlink

        def _fail_target(self: Path, *args, **kwargs):
            if self == target:
                raise OSError("locked blob")
            return real_unlink(self, *args, **kwargs)

        monkeypatch.setattr(Path, "unlink", _fail_target)

        res = client.delete("/api/devices/me", headers=hdr_a)
        assert res.status_code == 202
        assert res.json() == {
            "status": "revoked_partial_cleanup",
            "device_revoked": True,
            "deleted_scans": 0,
            "failed_scans": 1,
        }
        assert client.get("/api/scans", headers=hdr_a).status_code == 401


# ---------------------------------------------------------------------------
# 4. 90-day retention boundaries, dry-run, live purge, CLI confirm gate
# ---------------------------------------------------------------------------
def test_retention_cutoff_boundaries_and_dry_run(tmp_path: Path) -> None:
    now = datetime(2027, 4, 10, 12, 0, 0, tzinfo=timezone.utc)
    cutoff = compute_retention_cutoff(90, now=now)
    assert is_scan_expired(cutoff - timedelta(seconds=1), cutoff) is True
    assert is_scan_expired(cutoff, cutoff) is True
    assert is_scan_expired(cutoff + timedelta(seconds=1), cutoff) is False

    with pytest.raises(ValueError):
        compute_retention_cutoff(0)
    with pytest.raises(ValueError):
        compute_retention_cutoff(-10)
    with pytest.raises(ValueError):
        compute_retention_cutoff(True)  # type: ignore[arg-type]

    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        old_id = _create_scan(client, hdr_a)
        exact_id = _create_scan(client, hdr_a)
        fresh_id = _create_scan(client, hdr_a)

        conn = sqlite3.connect(str(tmp_path / "kavach.db"))
        conn.execute(
            "update scans set created_at = ? where id = ?",
            ((cutoff - timedelta(seconds=1)).isoformat().replace("+00:00", "Z"), old_id),
        )
        conn.execute(
            "update scans set created_at = ? where id = ?",
            (cutoff.isoformat().replace("+00:00", "Z"), exact_id),
        )
        conn.execute(
            "update scans set created_at = ? where id = ?",
            ((cutoff + timedelta(seconds=1)).isoformat().replace("+00:00", "Z"), fresh_id),
        )
        conn.commit()
        conn.close()

        store = LocalScanStore(tmp_path / "kavach.db", tmp_path / "storage")

        # Dry-run: zero deletions, non-PII summary.
        dry = purge_expired_scans(store, retention_days=90, now=now, dry_run=True)
        assert dry.dry_run is True
        assert dry.candidates_found == 2
        assert dry.deleted_scans == 0
        assert dry.would_delete_blobs >= 4
        serialized = json.dumps(dry.to_dict())
        assert dev_a not in serialized
        assert old_id not in serialized
        assert store.get_scan(old_id, dev_a) is not None
        assert store.get_scan(exact_id, dev_a) is not None

        # Live purge removes ONLY expired rows (old + exact cutoff) and preserves fresh.
        live = purge_expired_scans(store, retention_days=90, now=now, dry_run=False)
        assert live.dry_run is False
        assert live.deleted_scans == 2
        assert live.failed_scans == 0
        assert store.get_scan(old_id, dev_a) is None
        assert store.get_scan(exact_id, dev_a) is None
        assert store.get_scan(fresh_id, dev_a) is not None


def test_purge_cli_refuses_execute_without_exact_confirm(
    capsys: pytest.CaptureFixture[str],
) -> None:
    rc = purge_cli.main(["--execute", "--confirm", "WRONG"])
    assert rc == 2
    err = capsys.readouterr().err
    assert PURGE_CONFIRMATION_TOKEN in err


def test_adversarial_redaction_and_no_gemini_pii_leak() -> None:
    fake_api_key = "AIzaSyFAKEKEY1234567890ABCDEFGHIJ"
    fake_jwt = "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.sigValueXYZ123"
    fake_sb = "sb_secret_ABCDEFGHIJKLMNOPQRSTUVWXYZ1234567890"
    fake_sarvam = "srv_live_secret_000111222"
    fake_pepper = "super_secret_pepper_value_999888"
    raw = (
        f"\x1b[31merr\n\r\t{fake_jwt} {fake_sb} {fake_api_key}\x00\x7f "
        f"api-subscription-key: {fake_sarvam} DEVICE_TOKEN_PEPPER=\"{fake_pepper}\" "
        "Authorization: Bearer tok_secret_1234567890 "
        "/storage/v1/object/sign/scan-images/a.jpg?token=URL_SIG&exp=999"
    )
    redacted = redact_sensitive_text(raw, secrets=(fake_api_key, fake_pepper), max_chars=500)
    for forbidden in (
        fake_api_key,
        fake_jwt,
        fake_sb,
        fake_sarvam,
        fake_pepper,
        "tok_secret_1234567890",
        "URL_SIG",
        "\n",
        "\r",
        "\t",
        "\x1b",
        "\x00",
        "\x7f",
    ):
        assert forbidden not in redacted, f"Forbidden token leaked: {forbidden!r}"

    class FakePiiError(Exception):
        code = 400
        status = "INVALID_ARGUMENT"
        message = "Tenant Rajesh Kumar PAN ABCDE1234F rent Rs 25000"

    ctx = format_gemini_error_context(FakePiiError(), api_key=fake_api_key)
    assert ctx["code"] == 400
    assert ctx["status"] == "INVALID_ARGUMENT"
    assert ctx["message"] == ""
    assert "Rajesh" not in json.dumps(ctx)
    assert "ABCDE1234F" not in json.dumps(ctx)

    class BadStatusError(Exception):
        code = True  # bool must not be accepted as int HTTP code
        status = "not valid status\nFORGED"

    bad_ctx = format_gemini_error_context(BadStatusError())
    assert bad_ctx["code"] is None
    assert bad_ctx["status"] is None


def test_is_owned_storage_key_rejects_adversarial_inputs() -> None:
    assert is_owned_storage_key("devA/scan1/page-1.jpg", "devA", "scan1") is True
    bad_keys = [
        "devA/scan1/page-1.jpg\n",
        "devA/scan1/page-1.jpg\r",
        "devA/scan1/page-1.jpg\t",
        "devA/scan1/page-1.jpg ",
        " devA/scan1/page-1.jpg",
        "devA/scan1/page\x001.jpg",
        "devA\\scan1\\page-1.jpg",
        "devA//scan1/page-1.jpg",
        "devA/scan1/..secret.jpg",
        "devA/scan1/-leading.jpg",
        "devA/scan1/.",
        "devB/scan1/page-1.jpg",
        "devA/scan2/page-1.jpg",
        "devA2/scan1/page-1.jpg",
        "",
    ]
    for bad in bad_keys:
        assert is_owned_storage_key(bad, "devA", "scan1") is False, f"Should reject {bad!r}"


def test_post_scan_rejects_device_revoked_during_extraction(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app import main as main_mod
    from app.db import DeviceRevokedError

    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        orig_extract = main_mod.extract_document

        def _extract_and_revoke(*args, **kwargs):
            # Simulate concurrent DELETE /api/devices/me completing while Gemini runs.
            store = client.app.state.store  # type: ignore[attr-defined]
            assert store.revoke_device(dev_a) is True
            return orig_extract(*args, **kwargs)

        monkeypatch.setattr(main_mod, "extract_document", _extract_and_revoke)
        res = client.post(
            "/api/scan",
            headers=hdr_a,
            data={"doc_type": "shop_lease", "business_profile": "udyam_micro", "language": "en"},
            files=[("files[]", ("page1.jpg", _sharp_jpeg(), "image/jpeg"))],
        )
        assert res.status_code == 401
        assert list((tmp_path / "storage").rglob("*.*")) == []

    # Verify SupabaseScanStore compensating rollback on post-insert revocation race.
    scan_id = str(uuid.uuid4())
    state = {"active_checks": 0, "inserted": False, "rolled_back": False, "removed": []}

    class FakeStorageBucket:
        def __init__(self, bucket: str):
            self.bucket = bucket

        def upload(self, path: str, file: bytes, file_options: dict):
            return {"path": path}

        def create_signed_url(self, key: str, ttl: int):
            return {"signedURL": f"https://example.test/{key}?exp={ttl}"}

        def remove(self, keys: list[str]):
            state["removed"].extend(keys)
            return [{"name": k} for k in keys]

    class FakeTable:
        def __init__(self, name: str):
            self.name = name
            self.op = ""

        def select(self, *_a):
            self.op = "select"
            return self

        def insert(self, *_a):
            self.op = "insert"
            return self

        def delete(self):
            self.op = "delete"
            return self

        def eq(self, *_a):
            return self

        def limit(self, *_a):
            return self

        def execute(self):
            if self.name == "devices":
                state["active_checks"] += 1
                # Active before upload, revoked by the time insert completes!
                revoked_at = None if state["active_checks"] == 1 else "2027-01-02T00:00:00Z"
                return py_types.SimpleNamespace(data=[{"revoked_at": revoked_at}])
            if self.op == "insert":
                state["inserted"] = True
                return py_types.SimpleNamespace(data=[{"id": scan_id}])
            if self.op == "delete":
                state["rolled_back"] = True
                return py_types.SimpleNamespace(data=[{"id": scan_id}])
            return py_types.SimpleNamespace(data=[])

    sb_store = SupabaseScanStore.__new__(SupabaseScanStore)
    sb_store._client = py_types.SimpleNamespace(
        storage=py_types.SimpleNamespace(from_=lambda b: FakeStorageBucket(b)),
        table=lambda name: FakeTable(name),
    )
    sb_store._signed_url_ttl = 1800

    from app.db import PreparedBlob
    from app.schemas import BusinessProfile, CostBreakdown, ScanReport

    dummy_report = ScanReport(
        id=scan_id,
        device_id="dev-race-sb",
        title="Race Lease",
        doc_type=DocType.SHOP_LEASE,
        business_profile=BusinessProfile.UDYAM_MICRO,
        created_at=datetime.now(timezone.utc),
        image_urls=[],
        audio_summary_url=None,
        audio_summary_text_en="en",
        audio_summary_text_kn="kn",
        cost_breakdown=CostBreakdown(printed_monthly_cost=100, true_monthly_cost=100),
        findings=[],
    )
    with pytest.raises(DeviceRevokedError):
        sb_store.save_scan(
            report=dummy_report,
            image_blobs=[PreparedBlob(data=b"img", content_type="image/jpeg", extension="jpg")],
            summary_audio=None,
            finding_audios={},
            require_active_device=True,
        )
    assert state["inserted"] is True
    assert state["rolled_back"] is True
    assert len(state["removed"]) == 1


def test_malformed_and_mixed_timestamps_in_retention_listing(tmp_path: Path) -> None:
    now = datetime(2027, 4, 10, 12, 0, 0, tzinfo=timezone.utc)
    cutoff = compute_retention_cutoff(90, now=now)
    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        bad_id = _create_scan(client, hdr_a)
        empty_id = _create_scan(client, hdr_a)
        naive_old_id = _create_scan(client, hdr_a)
        aware_old_id = _create_scan(client, hdr_a)
        fresh_id = _create_scan(client, hdr_a)

        conn = sqlite3.connect(str(tmp_path / "kavach.db"))
        conn.execute("update scans set created_at = 'not-a-timestamp' where id = ?", (bad_id,))
        conn.execute("update scans set created_at = '' where id = ?", (empty_id,))
        conn.execute(
            "update scans set created_at = ? where id = ?",
            ((cutoff - timedelta(days=2)).replace(tzinfo=None).isoformat(), naive_old_id),
        )
        conn.execute(
            "update scans set created_at = ? where id = ?",
            ((cutoff - timedelta(days=1)).isoformat(), aware_old_id),
        )
        conn.execute(
            "update scans set created_at = ? where id = ?",
            ((cutoff + timedelta(days=1)).isoformat(), fresh_id),
        )
        conn.commit()
        conn.close()

        store = LocalScanStore(tmp_path / "kavach.db", tmp_path / "storage")
        audit = purge_expired_scans(store, retention_days=90, now=now, dry_run=True)
        assert audit.backend == "local"
        assert audit.candidates_found == 2
        assert audit.skipped_invalid_timestamps == 2


def test_purge_cli_supabase_guard_blocks_execute_without_allow_flag(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_settings = Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="dummy-non-real-key-placeholder",
    )
    monkeypatch.setattr(purge_cli, "load_settings", lambda: fake_settings)
    rc = purge_cli.main(["--execute", "--confirm", PURGE_CONFIRMATION_TOKEN])
    assert rc == 2
    err = capsys.readouterr().err
    assert "backend=supabase" in err
    assert "--allow-supabase" in err


def test_delete_scan_sanitizes_log_injection_in_scan_id(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.db import StorageError

    with _make_client(tmp_path) as client:
        _dev, hdr = _register_device(client)
        store = client.app.state.store  # type: ignore[attr-defined]
        monkeypatch.setattr(store, "delete_scan", lambda *_a, **_kw: (_ for _ in ()).throw(StorageError("boom")))
        with caplog.at_level(logging.ERROR, logger="app.main"):
            res = client.delete("/api/scans/bad-id%0AFORGED_LOG", headers=hdr)
        assert res.status_code == 502
        assert caplog.records
        for rec in caplog.records:
            msg = rec.getMessage()
            assert "\n" not in msg
            assert "\r" not in msg


def test_local_delete_scan_db_failure_after_blob_cleanup_logs_explicitly(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    from app.db import StorageError

    with _make_client(tmp_path) as client:
        dev_a, hdr_a = _register_device(client)
        scan_id = _create_scan(client, hdr_a)
        store = LocalScanStore(tmp_path / "kavach.db", tmp_path / "storage")

        class BrokenDeleteConn:
            def __init__(self, real_conn: sqlite3.Connection):
                self._conn = real_conn

            def execute(self, sql: str, params=()):
                if sql.strip().lower().startswith("delete from scans"):
                    raise sqlite3.OperationalError("simulated db delete failure")
                return self._conn.execute(sql, params)

            def commit(self):
                return self._conn.commit()

            def close(self):
                return self._conn.close()

        real_connect = store._connect
        monkeypatch.setattr(store, "_connect", lambda: BrokenDeleteConn(real_connect()))
        with caplog.at_level(logging.ERROR, logger="app.db"):
            with pytest.raises(StorageError, match="Database delete failed after storage cleanup"):
                store.delete_scan(scan_id, dev_a)

        assert any("db_delete_failed" in rec.getMessage() for rec in caplog.records)


def test_purge_cli_supabase_allow_flag_runs_with_mocked_store(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    fake_settings = Settings(
        supabase_url="https://example.supabase.co",
        supabase_service_role_key="dummy-non-real-key-placeholder",
    )

    class FakeSupabaseStore:
        backend_name = "supabase"
        last_skipped_invalid_timestamps = 0

        def list_expired_scans(self, _cutoff, limit: int = 100):
            return []

    monkeypatch.setattr(purge_cli, "load_settings", lambda: fake_settings)
    monkeypatch.setattr(purge_cli, "create_store", lambda _cfg: FakeSupabaseStore())
    rc = purge_cli.main(
        ["--execute", "--confirm", PURGE_CONFIRMATION_TOKEN, "--allow-supabase", "--days", "90"]
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert "backend=supabase mode=execute" in captured.err
    payload = json.loads(captured.out)
    assert payload["backend"] == "supabase"
    assert payload["dry_run"] is False
    assert payload["candidates_found"] == 0
