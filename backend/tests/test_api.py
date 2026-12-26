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

        # Cross-device media read must be rejected with 404.
        cross_wav_path = wav_path.replace("device_id=device-alpha", "device_id=device-beta")
        assert client.get(cross_wav_path).status_code == 404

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

        # Cross-device & unknown ID reads return 404; missing device_id returns 422.
        assert (
            client.get(f"/api/scans/{report.id}", params={"device_id": "device-beta"}).status_code
            == 404
        )
        assert (
            client.get("/api/scans/non-existent-id", params={"device_id": "device-alpha"}).status_code
            == 404
        )
        assert client.get(f"/api/scans/{report.id}").status_code == 422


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
