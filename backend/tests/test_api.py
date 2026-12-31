"""Offline end-to-end API integration tests for Kavach FastAPI backend.

Runs strictly with `MOCK_AI=true` and isolated SQLite/local-disk storage under
`tmp_path` so the repo stays clean and zero live external calls occur.
"""

from __future__ import annotations

import io
from pathlib import Path
import wave

import cv2
from fastapi.testclient import TestClient
import httpx
import numpy as np
from PIL import Image
import pytest

from app.config import Settings
from app.db import (
    MAX_STORAGE_IMAGE_BYTES,
    LocalScanStore,
    compress_image_for_storage,
)
from app.legibility import MAX_IMAGE_BYTES
from app.main import create_app
from app.schemas import (
    BusinessProfile,
    DocType,
    LegibilityResponse,
    ProblemQuadrant,
    ScanReport,
    ScanSummary,
    StatusBadge,
)
from app.tts import build_minimal_silent_wav, synthesize_kannada


def _make_sharp_jpeg(width: int = 800, height: int = 1000) -> bytes:
    """Create a synthetic high-contrast contract page encoded as JPEG bytes."""
    img = np.full((height, width, 3), 236, dtype=np.uint8)
    cv2.rectangle(img, (24, 24), (width - 24, height - 24), (25, 25, 25), 3)
    cv2.line(img, (width // 2, 24), (width // 2, height - 24), (60, 60, 60), 1)
    lines = [
        "COMMERCIAL RENTAL AGREEMENT - 11 MONTHS",
        "1. Monthly Base Rent: Rs. 22,000/-",
        "2. Security Deposit: Rs. 2,50,000/-",
        "3. CAM & Maintenance: Rs. 3,500/-",
        "4. Annual Escalation: 15% on renewal",
        "5. Notice Period: 15 days written notice",
    ]
    y = 70
    while y < height - 50:
        text = lines[(y // 40) % len(lines)]
        cv2.putText(
            img,
            text,
            (48, y),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.72,
            (18, 18, 18),
            2,
            cv2.LINE_AA,
        )
        y += 38
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    assert ok
    return encoded.tobytes()


def _make_quadrant_blurred_jpeg(quadrant: ProblemQuadrant = ProblemQuadrant.BOTTOM_RIGHT) -> bytes:
    raw = _make_sharp_jpeg()
    img = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
    assert img is not None
    h, w = img.shape[:2]
    mid_h, mid_w = h // 2, w // 2
    slices = {
        ProblemQuadrant.TOP_LEFT: (slice(0, mid_h), slice(0, mid_w)),
        ProblemQuadrant.TOP_RIGHT: (slice(0, mid_h), slice(mid_w, w)),
        ProblemQuadrant.BOTTOM_LEFT: (slice(mid_h, h), slice(0, mid_w)),
        ProblemQuadrant.BOTTOM_RIGHT: (slice(mid_h, h), slice(mid_w, w)),
    }
    ys, xs = slices[quadrant]
    img[ys, xs] = cv2.GaussianBlur(img[ys, xs], (51, 51), 18)
    ok, encoded = cv2.imencode(".jpg", img, [int(cv2.IMWRITE_JPEG_QUALITY), 92])
    assert ok
    return encoded.tobytes()


def _build_test_client(tmp_path: Path, **setting_overrides) -> TestClient:
    settings = Settings(
        mock_ai=setting_overrides.pop("mock_ai", True),
        gemini_api_key=setting_overrides.pop("gemini_api_key", None),
        sarvam_api_key=setting_overrides.pop("sarvam_api_key", None),
        supabase_url=None,
        supabase_service_role_key=None,
        allowed_origins=["http://localhost:8081"],
        local_db_path=tmp_path / "kavach.db",
        local_storage_dir=tmp_path / "storage",
        **setting_overrides,
    )
    app = create_app(settings=settings)
    return TestClient(app)


def _block_live_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbidden_transport(self, request):  # noqa: ANN001
        raise AssertionError(f"Unexpected live outbound HTTP request to {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _forbidden_transport)


def test_health_endpoint_exposes_no_secrets(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        res = client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body == {
        "status": "ok",
        "mock_ai": True,
        "storage_backend": "local",
    }
    assert "key" not in str(body).lower()
    assert "secret" not in str(body).lower()


def test_legibility_endpoint_sharp_quadrant_blur_invalid_and_oversized(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        sharp = _make_sharp_jpeg()
        res_ok = client.post(
            "/api/legibility",
            files={"file": ("page1.jpg", sharp, "image/jpeg")},
            data={"page_number": "1"},
        )
        assert res_ok.status_code == 200
        parsed_ok = LegibilityResponse.model_validate(res_ok.json())
        assert parsed_ok.is_legible is True
        assert parsed_ok.problem_quadrant is None

        blurry = _make_quadrant_blurred_jpeg(ProblemQuadrant.BOTTOM_RIGHT)
        res_blur = client.post(
            "/api/legibility",
            files={"file": ("page1.jpg", blurry, "image/jpeg")},
            data={"page_number": "1"},
        )
        assert res_blur.status_code == 200
        parsed_blur = LegibilityResponse.model_validate(res_blur.json())
        assert parsed_blur.is_legible is False
        assert parsed_blur.problem_quadrant == ProblemQuadrant.BOTTOM_RIGHT

        res_bad = client.post(
            "/api/legibility",
            files={"file": ("bad.jpg", b"not-a-valid-image", "image/jpeg")},
            data={"page_number": "1"},
        )
        assert res_bad.status_code == 400

        res_bad_page = client.post(
            "/api/legibility",
            files={"file": ("page1.jpg", sharp, "image/jpeg")},
            data={"page_number": "0"},
        )
        assert res_bad_page.status_code == 422

        oversized = b"\x00" * (MAX_IMAGE_BYTES + 1)
        res_big = client.post(
            "/api/legibility",
            files={"file": ("huge.jpg", oversized, "image/jpeg")},
            data={"page_number": "1"},
        )
        assert res_big.status_code == 413


def test_scan_shop_lease_end_to_end_and_media_access(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_live_http(monkeypatch)
    page1 = _make_sharp_jpeg()
    page2 = _make_sharp_jpeg()

    with _build_test_client(tmp_path) as client:
        res = client.post(
            "/api/scan",
            files=[
                ("files[]", ("page-1.jpg", page1, "image/jpeg")),
                ("files[]", ("page-2.jpg", page2, "image/jpeg")),
            ],
            data={
                "device_id": "device-alpha",
                "doc_type": DocType.SHOP_LEASE.value,
                "business_profile": BusinessProfile.UDYAM_MICRO.value,
                "language": "kn",
            },
        )
        assert res.status_code == 200
        report = ScanReport.model_validate(res.json())

        assert report.device_id == "device-alpha"
        assert report.doc_type == DocType.SHOP_LEASE
        assert len(report.image_urls) == 2

        # Pre-override printed base rent must stay 22,000; true cost = 22,000 + 3,000 + 3,500 + 2,500.
        assert report.cost_breakdown.printed_monthly_cost == 22000
        assert report.cost_breakdown.true_monthly_cost == 31000
        assert report.cost_breakdown.currency == "INR"
        add_on_labels = [a.label for a in report.cost_breakdown.add_ons]
        assert any("handwritten rent override" in lbl for lbl in add_on_labels)
        assert all("GST" not in lbl for lbl in add_on_labels)

        # Handwritten override finding flag check.
        hw_findings = [f for f in report.findings if f.id == "lease-handwritten-override"]
        assert len(hw_findings) == 1
        assert hw_findings[0].is_handwritten_override is True
        assert hw_findings[0].needs_human_review is True

        # Unanchored omissions must preserve null page_number, verbatim_quote, and bbox.
        unanchored_omissions = [
            f
            for f in report.findings
            if f.is_omission
            and f.page_number is None
            and f.verbatim_quote is None
            and f.bbox is None
        ]
        assert len(unanchored_omissions) >= 1

        # Audio summary URL serves valid WAV bytes for the owning device only.
        assert report.audio_summary_url is not None
        wav_path = report.audio_summary_url.replace("http://testserver", "")
        wav_res = client.get(wav_path)
        assert wav_res.status_code == 200
        assert wav_res.headers["content-type"].startswith("audio/wav")
        with wave.open(io.BytesIO(wav_res.content), "rb") as wav_file:
            assert wav_file.getnchannels() == 1
            assert wav_file.getnframes() > 0

        # Signed media URL must reject owner path swap or missing signature.
        cross_wav_path = wav_path.replace("/device-alpha/", "/device-beta/")
        assert client.get(cross_wav_path).status_code == 403
        unsigned_wav_path = wav_path.split("?", 1)[0]
        assert client.get(unsigned_wav_path).status_code == 401

        # Image URL resolves properly.
        img_path = report.image_urls[0].replace("http://testserver", "")
        img_res = client.get(img_path)
        assert img_res.status_code == 200
        assert img_res.headers["content-type"].startswith("image/jpeg")

        # GET /api/scans and GET /api/scans/{id} scoping & summary parity.
        list_res = client.get("/api/scans", params={"device_id": "device-alpha"})
        assert list_res.status_code == 200
        summaries = [ScanSummary.model_validate(item) for item in list_res.json()]
        assert len(summaries) == 1
        expected_summary = ScanSummary.from_report(report)
        assert summaries[0].id == expected_summary.id
        assert summaries[0].status_badge == StatusBadge.CRITICAL
        assert summaries[0].status_badge == expected_summary.status_badge
        assert summaries[0].walk_away_count == expected_summary.walk_away_count
        assert summaries[0].missing_count == expected_summary.missing_count
        assert summaries[0].true_monthly_cost == 31000

        detail_res = client.get(f"/api/scans/{report.id}", params={"device_id": "device-alpha"})
        assert detail_res.status_code == 200
        assert ScanReport.model_validate(detail_res.json()).id == report.id

        # Cross-device & unknown ID reads return 404; missing device_id returns 400 in legacy mode.
        assert (
            client.get(f"/api/scans/{report.id}", params={"device_id": "device-beta"}).status_code
            == 404
        )
        assert (
            client.get("/api/scans/non-existent-id", params={"device_id": "device-alpha"}).status_code
            == 404
        )
        assert client.get(f"/api/scans/{report.id}").status_code == 400


def test_scan_supplier_quote_net90_ca_review_and_files_alias(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_live_http(monkeypatch)
    page1 = _make_sharp_jpeg()

    with _build_test_client(tmp_path) as client:
        # Also verify plain `files` field alias works alongside `files[]`.
        res = client.post(
            "/api/scan",
            files=[("files", ("quote.jpg", page1, "image/jpeg"))],
            data={
                "device_id": "device-quote-1",
                "doc_type": DocType.SUPPLIER_QUOTE.value,
                "business_profile": BusinessProfile.UDYAM_MICRO.value,
                "language": "en",
            },
        )
        assert res.status_code == 200
        report = ScanReport.model_validate(res.json())

        # Unspecified GST must NOT be silently added to supplier quote total.
        assert report.cost_breakdown.printed_monthly_cost == 42000
        assert report.cost_breakdown.true_monthly_cost == 42000
        assert report.cost_breakdown.add_ons == []

        # Summary copy must not label supplier quote total as monthly / per month.
        assert "/mo" not in report.audio_summary_text_en.lower()
        assert "per month" not in report.audio_summary_text_en.lower()
        assert "monthly" not in report.audio_summary_text_en.lower()

        net90_findings = [f for f in report.findings if f.id == "quote-payment-over-45-review"]
        assert len(net90_findings) == 1
        assert net90_findings[0].needs_human_review is True
        assert net90_findings[0].statutory_ref is not None
        assert "MSMED" in net90_findings[0].statutory_ref
        assert "37(2)(g)" in net90_findings[0].statutory_ref

        # Unanchored omissions preserve null anchors.
        assert any(
            f.id == "quote-missing-damaged-return-window"
            and f.page_number is None
            and f.verbatim_quote is None
            and f.bbox is None
            for f in report.findings
        )

        # StatusBadge parity with ScanSummary.
        list_res = client.get("/api/scans", params={"device_id": "device-quote-1"})
        assert list_res.status_code == 200
        summaries = [ScanSummary.model_validate(item) for item in list_res.json()]
        assert summaries[0].status_badge == ScanSummary.from_report(report).status_badge
        assert summaries[0].status_badge == StatusBadge.CRITICAL


def test_scan_validation_errors(tmp_path: Path) -> None:
    page = _make_sharp_jpeg()
    with _build_test_client(tmp_path) as client:
        # Bad doc_type
        assert (
            client.post(
                "/api/scan",
                files=[("files[]", ("p.jpg", page, "image/jpeg"))],
                data={
                    "device_id": "dev-1",
                    "doc_type": "employment_contract",
                    "business_profile": "udyam_micro",
                },
            ).status_code
            == 422
        )
        # Bad business_profile
        assert (
            client.post(
                "/api/scan",
                files=[("files[]", ("p.jpg", page, "image/jpeg"))],
                data={
                    "device_id": "dev-1",
                    "doc_type": "shop_lease",
                    "business_profile": "enterprise_giant",
                },
            ).status_code
            == 422
        )
        # Missing files
        assert (
            client.post(
                "/api/scan",
                data={
                    "device_id": "dev-1",
                    "doc_type": "shop_lease",
                    "business_profile": "udyam_micro",
                },
            ).status_code
            == 400
        )
        # Path-traversal device_id
        assert (
            client.post(
                "/api/scan",
                files=[("files[]", ("p.jpg", page, "image/jpeg"))],
                data={
                    "device_id": "../evil",
                    "doc_type": "shop_lease",
                    "business_profile": "udyam_micro",
                },
            ).status_code
            == 400
        )
        # Invalid image bytes
        assert (
            client.post(
                "/api/scan",
                files=[("files[]", ("p.jpg", b"corrupt", "image/jpeg"))],
                data={
                    "device_id": "dev-1",
                    "doc_type": "shop_lease",
                    "business_profile": "udyam_micro",
                },
            ).status_code
            == 400
        )
        # Blank device_id on GET /api/scans
        assert client.get("/api/scans", params={"device_id": "   "}).status_code == 400


def test_blurry_page_still_scans_for_override_flow(tmp_path: Path) -> None:
    blurry = _make_quadrant_blurred_jpeg(ProblemQuadrant.TOP_LEFT)
    with _build_test_client(tmp_path) as client:
        res = client.post(
            "/api/scan",
            files=[("files[]", ("blurry.jpg", blurry, "image/jpeg"))],
            data={
                "device_id": "dev-blur-ok",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
            },
        )
    assert res.status_code == 200
    assert ScanReport.model_validate(res.json()).doc_type == DocType.SHOP_LEASE


def test_pre_storage_image_compression_caps_size_and_width() -> None:
    rng = np.random.default_rng(42)
    noisy = rng.integers(0, 256, size=(2200, 2400, 3), dtype=np.uint8)
    raw_buf = io.BytesIO()
    Image.fromarray(noisy).save(raw_buf, format="PNG")
    oversized_png = raw_buf.getvalue()
    assert len(oversized_png) > MAX_STORAGE_IMAGE_BYTES

    blob = compress_image_for_storage(oversized_png)
    assert blob.content_type == "image/jpeg"
    assert blob.extension == "jpg"
    assert len(blob.data) <= MAX_STORAGE_IMAGE_BYTES
    with Image.open(io.BytesIO(blob.data)) as compressed:
        assert compressed.width <= 1600


def test_tts_mock_unconfigured_and_live_error_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    _block_live_http(monkeypatch)

    # Mock mode returns valid minimal silent WAV bytes with zero network calls.
    mock_res = synthesize_kannada("ನಮಸ್ಕಾರ", Settings(mock_ai=True, sarvam_api_key=None))
    assert mock_res.is_mock is True
    assert mock_res.audio_bytes == build_minimal_silent_wav()
    with wave.open(io.BytesIO(mock_res.audio_bytes), "rb") as wf:
        assert wf.getnchannels() == 1
        assert wf.getsampwidth() == 2

    # Missing key with mock_ai=False also falls back cleanly without HTTP calls.
    no_key_res = synthesize_kannada("ನಮಸ್ಕಾರ", Settings(mock_ai=False, sarvam_api_key=None))
    assert no_key_res.is_mock is True
    assert no_key_res.audio_bytes is not None

    # Live HTTP failure degrades gracefully to None without leaking API key or crashing.
    def _boom_post(self, url, *args, **kwargs):  # noqa: ANN001
        raise httpx.ConnectError("simulated outage")

    monkeypatch.setattr(httpx.Client, "post", _boom_post)
    err_res = synthesize_kannada(
        "ನಮಸ್ಕಾರ",
        Settings(mock_ai=False, sarvam_api_key="dummy-non-live-key"),
    )
    assert err_res.is_mock is False
    assert err_res.audio_bytes is None


def test_local_store_path_traversal_guard(tmp_path: Path) -> None:
    store = LocalScanStore(
        db_path=tmp_path / "kavach.db",
        storage_dir=tmp_path / "storage",
    )
    assert store.resolve_media_path("unknown-bucket", "dev-1", "scan-1", "a.jpg") is None
    assert store.resolve_media_path("scan-images", "../dev", "scan-1", "a.jpg") is None
    assert store.resolve_media_path("scan-images", "dev-1", "scan-1", "../../secret.db") is None


def test_local_store_orders_newest_first_and_scopes_devices(tmp_path: Path) -> None:
    page = _make_sharp_jpeg()
    with _build_test_client(tmp_path) as client:
        r1 = client.post(
            "/api/scan",
            files=[("files[]", ("p1.jpg", page, "image/jpeg"))],
            data={
                "device_id": "dev-order",
                "doc_type": DocType.SHOP_LEASE.value,
                "business_profile": BusinessProfile.UDYAM_MICRO.value,
            },
        )
        r2 = client.post(
            "/api/scan",
            files=[("files[]", ("p2.jpg", page, "image/jpeg"))],
            data={
                "device_id": "dev-order",
                "doc_type": DocType.SUPPLIER_QUOTE.value,
                "business_profile": BusinessProfile.UDYAM_MICRO.value,
            },
        )
        assert r1.status_code == 200 and r2.status_code == 200
        id1, id2 = r1.json()["id"], r2.json()["id"]

        listed = client.get("/api/scans", params={"device_id": "dev-order"}).json()
        assert [row["id"] for row in listed] == [id2, id1]
        assert client.get("/api/scans", params={"device_id": "dev-empty"}).json() == []


def test_extractor_sanitizes_float_bbox_and_out_of_range_page() -> None:
    from app.extractor import _EvidenceItem, _sanitize_evidence

    evidence = _sanitize_evidence(
        [
            _EvidenceItem(
                key="Rent",
                page_number=1,
                verbatim_quote="  Rs. 25,000/-  ",
                bbox=[100.4, 50.6, 200.2, 900.9],
                is_handwritten_override=True,
            ),
            _EvidenceItem(
                key="BadBox",
                page_number=99,
                verbatim_quote="   ",
                bbox=[500.0, 100.0, 100.0, 200.0],
            ),
        ],
        max_page=2,
    )
    assert evidence["rent"].page_number == 1
    assert evidence["rent"].verbatim_quote == "Rs. 25,000/-"
    assert evidence["rent"].bbox == [100, 51, 200, 901]
    assert evidence["badbox"].page_number is None
    assert evidence["badbox"].verbatim_quote is None
    assert evidence["badbox"].bbox is None


def test_tts_live_success_payload_and_multiline_base64(monkeypatch: pytest.MonkeyPatch) -> None:
    import base64

    wav_bytes = build_minimal_silent_wav()
    b64 = base64.b64encode(wav_bytes).decode("ascii")
    multiline_b64 = b64[:20] + "\n" + b64[20:]
    captured: dict[str, object] = {}

    class _FakeResponse:
        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict[str, object]:
            return {"audios": [multiline_b64]}

    def _fake_post(self, url, json=None, headers=None, **kwargs):  # noqa: ANN001
        captured["url"] = url
        captured["json"] = json
        captured["headers"] = headers
        return _FakeResponse()

    monkeypatch.setattr(httpx.Client, "post", _fake_post)
    res = synthesize_kannada(
        "ನಮಸ್ಕಾರ",
        Settings(mock_ai=False, sarvam_api_key="dummy-non-live-key"),
    )
    assert res.is_mock is False
    assert res.audio_bytes == wav_bytes
    assert captured["json"]["model"] == "bulbul:v4-flash"
    assert captured["json"]["target_language_code"] == "kn-IN"


def test_supabase_store_signs_keys_and_scopes_device() -> None:
    from datetime import datetime, timezone
    from types import SimpleNamespace
    import uuid

    from app.db import PreparedBlob, SupabaseScanStore
    from app.schemas import CostBreakdown

    uploaded: list[tuple[str, str]] = []
    rows_db: list[dict[str, object]] = []

    class _FakeBucket:
        def __init__(self, name: str) -> None:
            self.name = name

        def upload(self, path: str, file: bytes, file_options: dict[str, str]) -> None:
            _ = (file, file_options)
            uploaded.append((self.name, path))

        def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
            return {"signedURL": f"https://signed.local/{self.name}/{path}?ttl={ttl}"}

    class _FakeStorage:
        def from_(self, bucket: str) -> _FakeBucket:
            return _FakeBucket(bucket)

    class _FakeQuery:
        def __init__(self) -> None:
            self._filters: dict[str, object] = {}
            self._insert_row: dict[str, object] | None = None

        def insert(self, row: dict[str, object]) -> "_FakeQuery":
            self._insert_row = row
            return self

        def select(self, _cols: str) -> "_FakeQuery":
            return self

        def eq(self, key: str, val: object) -> "_FakeQuery":
            self._filters[key] = val
            return self

        def order(self, _col: str, desc: bool = False) -> "_FakeQuery":
            _ = desc
            return self

        def execute(self) -> SimpleNamespace:
            if self._insert_row is not None:
                rows_db.append(self._insert_row)
                return SimpleNamespace(data=[self._insert_row])
            matched = [
                r
                for r in rows_db
                if all(r.get(k) == v for k, v in self._filters.items())
            ]
            return SimpleNamespace(data=matched)

    class _FakeClient:
        storage = _FakeStorage()

        def table(self, _name: str) -> _FakeQuery:
            return _FakeQuery()

    store = object.__new__(SupabaseScanStore)
    store._client = _FakeClient()
    store._signed_url_ttl = 600

    scan_id = str(uuid.uuid4())
    report = ScanReport(
        id=scan_id,
        device_id="dev-owner",
        title="Test Supabase Scan",
        doc_type=DocType.SUPPLIER_QUOTE,
        business_profile=BusinessProfile.UDYAM_MICRO,
        created_at=datetime.now(timezone.utc),
        image_urls=[],
        audio_summary_url=None,
        audio_summary_text_en="Summary",
        audio_summary_text_kn="ಸಾರಾಂಶ",
        cost_breakdown=CostBreakdown(
            printed_monthly_cost=10000,
            true_monthly_cost=10000,
            currency="INR",
            add_ons=[],
        ),
        findings=[],
    )

    saved = store.save_scan(
        report=report,
        image_blobs=[PreparedBlob(data=b"img", content_type="image/jpeg", extension="jpg")],
        summary_audio=PreparedBlob(data=b"wav", content_type="audio/wav", extension="wav"),
        finding_audios={},
    )
    # DB stores object keys, NOT expiring signed URLs.
    assert rows_db[0]["image_urls"] == [f"dev-owner/{scan_id}/page-1.jpg"]
    assert rows_db[0]["audio_summary_url"] == f"dev-owner/{scan_id}/summary-kn.wav"
    assert saved.image_urls[0].startswith("https://signed.local/scan-images/")
    assert saved.audio_summary_url.startswith("https://signed.local/kannada-audio/")

    # Cross-device & non-UUID reads return None.
    assert store.get_scan(scan_id, "dev-owner") is not None
    assert store.get_scan(scan_id, "dev-other") is None
    assert store.get_scan("not-a-uuid", "dev-owner") is None
    assert len(store.list_scans("dev-owner")) == 1
    assert store.list_scans("dev-other") == []


def test_security_headers_and_no_store_on_api_routes(tmp_path: Path) -> None:
    with _build_test_client(tmp_path) as client:
        health_res = client.get("/health")
        assert health_res.status_code == 200
        assert health_res.headers["x-content-type-options"] == "nosniff"
        assert health_res.headers["x-frame-options"] == "DENY"
        assert health_res.headers["referrer-policy"] == "no-referrer"

        api_res = client.get("/api/scans", params={"device_id": "device-sec-check"})
        assert api_res.status_code == 200
        assert api_res.headers["x-content-type-options"] == "nosniff"
        assert api_res.headers["x-frame-options"] == "DENY"
        assert api_res.headers["referrer-policy"] == "no-referrer"
        assert api_res.headers["cache-control"] == "no-store"


def test_scan_rejects_corrupted_empty_and_too_many_pages(tmp_path: Path) -> None:
    page = _make_sharp_jpeg()
    with _build_test_client(tmp_path) as client:
        empty_res = client.post(
            "/api/scan",
            data={
                "device_id": "dev-edge",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
                "language": "en",
            },
            files=[("files[]", ("empty.jpg", b"", "image/jpeg"))],
        )
        assert empty_res.status_code == 400

        bad_img_res = client.post(
            "/api/scan",
            data={
                "device_id": "dev-edge",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
                "language": "en",
            },
            files=[("files[]", ("corrupt.jpg", b"not-an-image", "image/jpeg"))],
        )
        assert bad_img_res.status_code == 400

        bad_dev_res = client.post(
            "/api/scan",
            data={
                "device_id": "../bad-id",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
                "language": "en",
            },
            files=[("files[]", ("page1.jpg", page, "image/jpeg"))],
        )
        assert bad_dev_res.status_code == 400

        too_many_res = client.post(
            "/api/scan",
            data={
                "device_id": "dev-edge",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
                "language": "en",
            },
            files=[("files[]", (f"page{i}.jpg", page, "image/jpeg")) for i in range(11)],
        )
        assert too_many_res.status_code == 400


def test_scan_extraction_error_returns_502_and_persists_nothing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.extractor import ExtractionError
    import app.main as main_mod

    def _boom(*args, **kwargs):  # noqa: ANN002, ANN003
        raise ExtractionError("Document extraction failed")

    monkeypatch.setattr(main_mod, "extract_document", _boom)
    page = _make_sharp_jpeg()
    with _build_test_client(tmp_path) as client:
        res = client.post(
            "/api/scan",
            data={
                "device_id": "dev-502",
                "doc_type": "shop_lease",
                "business_profile": "udyam_micro",
                "language": "en",
            },
            files=[("files[]", ("page1.jpg", page, "image/jpeg"))],
        )
        assert res.status_code == 502
        assert res.json()["detail"] == "Document extraction failed"
        assert client.get("/api/scans", params={"device_id": "dev-502"}).json() == []


def test_legibility_rejects_excessive_pixel_dimensions(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.legibility as leg_mod

    monkeypatch.setattr(leg_mod, "MAX_IMAGE_PIXELS", 10_000)
    oversized_dims = _make_sharp_jpeg(width=200, height=200)  # 40,000 px > 10,000 px
    with _build_test_client(tmp_path) as client:
        res = client.post(
            "/api/legibility",
            files={"file": ("bomb.jpg", oversized_dims, "image/jpeg")},
            data={"page_number": "1"},
        )
    assert res.status_code == 400
    assert "pixel count" in res.json()["detail"].lower()


def test_supabase_store_cleans_up_uploaded_blobs_on_db_insert_failure() -> None:
    from datetime import datetime, timezone
    import uuid

    from app.db import PreparedBlob, StorageError, SupabaseScanStore
    from app.schemas import CostBreakdown

    removed: dict[str, list[str]] = {}

    class _FakeBucket:
        def __init__(self, name: str) -> None:
            self.name = name

        def upload(self, path: str, file: bytes, file_options: dict[str, str]) -> None:
            _ = (path, file, file_options)

        def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
            return {"signedURL": f"https://signed.local/{self.name}/{path}?ttl={ttl}"}

        def remove(self, paths: list[str]) -> None:
            removed.setdefault(self.name, []).extend(paths)

    class _FakeStorage:
        def from_(self, bucket: str) -> _FakeBucket:
            return _FakeBucket(bucket)

    class _FailingQuery:
        def insert(self, _row: dict[str, object]) -> "_FailingQuery":
            return self

        def execute(self) -> None:
            raise RuntimeError("simulated DB insert error")

    class _FakeClient:
        storage = _FakeStorage()

        def table(self, _name: str) -> _FailingQuery:
            return _FailingQuery()

    store = object.__new__(SupabaseScanStore)
    store._client = _FakeClient()
    store._signed_url_ttl = 600

    scan_id = str(uuid.uuid4())
    report = ScanReport(
        id=scan_id,
        device_id="dev-clean",
        title="Cleanup Test",
        doc_type=DocType.SHOP_LEASE,
        business_profile=BusinessProfile.UDYAM_MICRO,
        created_at=datetime.now(timezone.utc),
        image_urls=[],
        audio_summary_url=None,
        audio_summary_text_en="Summary",
        audio_summary_text_kn="ಸಾರಾಂಶ",
        cost_breakdown=CostBreakdown(
            printed_monthly_cost=10000,
            true_monthly_cost=10000,
            currency="INR",
            add_ons=[],
        ),
        findings=[],
    )

    with pytest.raises(StorageError, match="Failed to persist scan"):
        store.save_scan(
            report=report,
            image_blobs=[PreparedBlob(data=b"img", content_type="image/jpeg", extension="jpg")],
            summary_audio=PreparedBlob(data=b"wav", content_type="audio/wav", extension="wav"),
            finding_audios={},
        )

    assert removed["scan-images"] == [f"dev-clean/{scan_id}/page-1.jpg"]
    assert removed["kannada-audio"] == [f"dev-clean/{scan_id}/summary-kn.wav"]


def _make_sample_report(scan_id: str, device_id: str = "dev-store") -> ScanReport:
    from datetime import datetime, timezone
    from app.schemas import CostBreakdown

    return ScanReport(
        id=scan_id,
        device_id=device_id,
        title="Store Reliability Test",
        doc_type=DocType.SHOP_LEASE,
        business_profile=BusinessProfile.UDYAM_MICRO,
        created_at=datetime.now(timezone.utc),
        image_urls=[],
        audio_summary_url=None,
        audio_summary_text_en="Summary",
        audio_summary_text_kn="ಸಾರಾಂಶ",
        cost_breakdown=CostBreakdown(
            printed_monthly_cost=10000,
            true_monthly_cost=10000,
            currency="INR",
            add_ons=[],
        ),
        findings=[],
    )


def test_local_store_cleanup_on_db_failure_and_preserves_existing_scan(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import sqlite3
    import uuid
    from app.db import PreparedBlob, StorageError

    store = LocalScanStore(
        db_path=tmp_path / "kavach.db",
        storage_dir=tmp_path / "storage",
    )

    # 1. Save a valid scan first.
    existing_id = str(uuid.uuid4())
    existing_report = _make_sample_report(existing_id, device_id="dev-local")
    store.save_scan(
        report=existing_report,
        image_blobs=[PreparedBlob(data=b"valid-img", content_type="image/jpeg", extension="jpg")],
        summary_audio=PreparedBlob(data=b"valid-wav", content_type="audio/wav", extension="wav"),
        finding_audios={},
    )
    img_path = tmp_path / "storage" / "scan-images" / "dev-local" / existing_id / "page-1.jpg"
    aud_path = tmp_path / "storage" / "kannada-audio" / "dev-local" / existing_id / "summary-kn.wav"
    assert img_path.read_bytes() == b"valid-img"
    assert aud_path.read_bytes() == b"valid-wav"

    # 2. Duplicate scan ID must fail WITHOUT overwriting or deleting existing valid blobs.
    dup_report = _make_sample_report(existing_id, device_id="dev-local")
    with pytest.raises(StorageError, match="already exists"):
        store.save_scan(
            report=dup_report,
            image_blobs=[PreparedBlob(data=b"bad-img", content_type="image/jpeg", extension="jpg")],
            summary_audio=PreparedBlob(data=b"bad-wav", content_type="audio/wav", extension="wav"),
            finding_audios={},
        )
    assert img_path.read_bytes() == b"valid-img"
    assert aud_path.read_bytes() == b"valid-wav"

    # 3. DB insert failure on a NEW scan must clean up newly written files.
    new_id = str(uuid.uuid4())
    new_report = _make_sample_report(new_id, device_id="dev-local")
    real_connect = store._connect

    class _FailingConn:
        def __init__(self, conn: sqlite3.Connection) -> None:
            self._conn = conn

        def execute(self, sql: str, params=()):  # noqa: ANN001
            if sql.strip().lower().startswith("insert into scans"):
                raise sqlite3.OperationalError("simulated local DB insert error")
            return self._conn.execute(sql, params)

        def commit(self) -> None:
            self._conn.commit()

        def close(self) -> None:
            self._conn.close()

    monkeypatch.setattr(store, "_connect", lambda: _FailingConn(real_connect()))
    with pytest.raises(StorageError, match="Failed to persist scan"):
        store.save_scan(
            report=new_report,
            image_blobs=[PreparedBlob(data=b"new-img", content_type="image/jpeg", extension="jpg")],
            summary_audio=PreparedBlob(data=b"new-wav", content_type="audio/wav", extension="wav"),
            finding_audios={},
        )
    assert not (tmp_path / "storage" / "scan-images" / "dev-local" / new_id / "page-1.jpg").exists()
    assert not (tmp_path / "storage" / "kannada-audio" / "dev-local" / new_id / "summary-kn.wav").exists()
    # Original scan blobs remain intact.
    assert img_path.read_bytes() == b"valid-img"
    assert aud_path.read_bytes() == b"valid-wav"


def test_supabase_store_duplicate_id_does_not_overwrite_or_delete_existing_blobs() -> None:
    import uuid
    from app.db import PreparedBlob, StorageError, SupabaseScanStore

    blobs: dict[tuple[str, str], bytes] = {}
    removed: list[tuple[str, str]] = []
    seen_upsert_flags: list[str] = []

    class _FakeBucket:
        def __init__(self, name: str) -> None:
            self.name = name

        def upload(self, path: str, file: bytes, file_options: dict[str, str]) -> None:
            seen_upsert_flags.append(file_options.get("upsert", ""))
            if file_options.get("upsert") != "false":
                raise AssertionError("upload must disable upsert to protect existing blobs")
            key = (self.name, path)
            if key in blobs:
                raise RuntimeError("The resource already exists")
            blobs[key] = file

        def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
            return {"signedURL": f"https://signed.local/{self.name}/{path}?ttl={ttl}"}

        def remove(self, paths: list[str]) -> None:
            for p in paths:
                removed.append((self.name, p))
                blobs.pop((self.name, p), None)

    class _FakeStorage:
        def from_(self, bucket: str) -> _FakeBucket:
            return _FakeBucket(bucket)

    class _FakeQuery:
        def insert(self, _row: dict[str, object]) -> "_FakeQuery":
            return self

        def execute(self) -> None:
            return None

    class _FakeClient:
        storage = _FakeStorage()

        def table(self, _name: str) -> _FakeQuery:
            return _FakeQuery()

    store = object.__new__(SupabaseScanStore)
    store._client = _FakeClient()
    store._signed_url_ttl = 600

    scan_id = str(uuid.uuid4())
    report = _make_sample_report(scan_id, device_id="dev-dup")
    store.save_scan(
        report=report,
        image_blobs=[PreparedBlob(data=b"orig-img", content_type="image/jpeg", extension="jpg")],
        summary_audio=PreparedBlob(data=b"orig-wav", content_type="audio/wav", extension="wav"),
        finding_audios={},
    )

    with pytest.raises(StorageError, match="Failed to persist scan"):
        store.save_scan(
            report=report,
            image_blobs=[PreparedBlob(data=b"new-img", content_type="image/jpeg", extension="jpg")],
            summary_audio=PreparedBlob(data=b"new-wav", content_type="audio/wav", extension="wav"),
            finding_audios={},
        )

    assert all(flag == "false" for flag in seen_upsert_flags)
    assert removed == []
    assert blobs[("scan-images", f"dev-dup/{scan_id}/page-1.jpg")] == b"orig-img"
    assert blobs[("kannada-audio", f"dev-dup/{scan_id}/summary-kn.wav")] == b"orig-wav"


def test_supabase_store_mid_upload_failure_and_cleanup_error_preservation() -> None:
    import uuid
    from app.db import PreparedBlob, StorageError, SupabaseScanStore

    removed: dict[str, list[str]] = {}
    upload_count = 0

    class _PartialFailBucket:
        def __init__(self, name: str) -> None:
            self.name = name

        def upload(self, path: str, file: bytes, file_options: dict[str, str]) -> None:
            nonlocal upload_count
            _ = (file, file_options)
            upload_count += 1
            if upload_count == 2:
                raise RuntimeError(f"mid-upload failure on {path}")

        def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
            return {"signedURL": f"https://signed.local/{self.name}/{path}?ttl={ttl}"}

        def remove(self, paths: list[str]) -> None:
            removed.setdefault(self.name, []).extend(paths)

    class _PartialStorage:
        def from_(self, bucket: str) -> _PartialFailBucket:
            return _PartialFailBucket(bucket)

    class _NoopQuery:
        def insert(self, _row: dict[str, object]) -> "_NoopQuery":
            return self

        def execute(self) -> None:
            raise AssertionError("DB insert should not run after mid-upload failure")

    class _PartialClient:
        storage = _PartialStorage()

        def table(self, _name: str) -> _NoopQuery:
            return _NoopQuery()

    store = object.__new__(SupabaseScanStore)
    store._client = _PartialClient()
    store._signed_url_ttl = 600

    scan_id = str(uuid.uuid4())
    report = _make_sample_report(scan_id, device_id="dev-mid")
    with pytest.raises(StorageError, match="Failed to persist scan") as exc_info:
        store.save_scan(
            report=report,
            image_blobs=[
                PreparedBlob(data=b"p1", content_type="image/jpeg", extension="jpg"),
                PreparedBlob(data=b"p2", content_type="image/jpeg", extension="jpg"),
            ],
            summary_audio=None,
            finding_audios={},
        )
    assert isinstance(exc_info.value.__cause__, RuntimeError)
    # Only page-1 (which succeeded) is removed; page-2 (which failed) is NOT.
    assert removed == {"scan-images": [f"dev-mid/{scan_id}/page-1.jpg"]}

    # Now verify original DB exception is preserved even when cleanup remove() itself throws.
    class _AlwaysUploadBucket:
        def __init__(self, name: str) -> None:
            self.name = name

        def upload(self, path: str, file: bytes, file_options: dict[str, str]) -> None:
            _ = (path, file, file_options)

        def create_signed_url(self, path: str, ttl: int) -> dict[str, str]:
            return {"signedURL": f"https://signed.local/{self.name}/{path}?ttl={ttl}"}

        def remove(self, paths: list[str]) -> None:
            _ = paths
            raise OSError("cleanup storage outage")

    class _CleanupFailClient:
        storage = type("_S", (), {"from_": lambda _self, name: _AlwaysUploadBucket(name)})()

        def table(self, _name: str):  # noqa: ANN201
            class _DbFail:
                def insert(self, _row):  # noqa: ANN001, ANN202
                    return self

                def execute(self):  # noqa: ANN202
                    raise ValueError("original db failure")

            return _DbFail()

    store._client = _CleanupFailClient()
    with pytest.raises(StorageError, match="Failed to persist scan") as exc_info2:
        store.save_scan(
            report=_make_sample_report(str(uuid.uuid4()), device_id="dev-mid"),
            image_blobs=[PreparedBlob(data=b"p1", content_type="image/jpeg", extension="jpg")],
            summary_audio=None,
            finding_audios={},
        )
    assert isinstance(exc_info2.value.__cause__, ValueError)
    assert "original db failure" in str(exc_info2.value.__cause__)
