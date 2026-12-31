"""Offline unit tests for the OpenCV legibility engine using synthetic images."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from app.legibility import (
    MAX_IMAGE_BYTES,
    LegibilityConfig,
    check_legibility,
    check_legibility_bytes,
    check_legibility_path,
)
from app.schemas import LegibilityResponse, ProblemQuadrant


def _make_sharp_document(width: int = 800, height: int = 1000) -> np.ndarray:
    """Create a synthetic high-contrast contract page with dense text and borders."""
    img = np.full((height, width, 3), 236, dtype=np.uint8)
    cv2.rectangle(img, (24, 24), (width - 24, height - 24), (25, 25, 25), 3)
    cv2.line(img, (width // 2, 24), (width // 2, height - 24), (60, 60, 60), 1)

    lines = [
        "COMMERCIAL RENTAL AGREEMENT - 11 MONTHS",
        "1. Monthly Base Rent: Rs. 25,000/-",
        "2. Security Deposit: Rs. 2,50,000/-",
        "3. CAM & Maintenance: Rs. 3,500/-",
        "4. Annual Escalation: 5% on renewal",
        "5. Notice Period: 30 days written notice",
        "6. BESCOM Sub-meter actual tariff billed",
        "7. Refund within 15 days of handover",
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
    return img


def _blur_quadrant(img: np.ndarray, quadrant: ProblemQuadrant) -> np.ndarray:
    out = img.copy()
    h, w = out.shape[:2]
    mid_h, mid_w = h // 2, w // 2
    slices = {
        ProblemQuadrant.TOP_LEFT: (slice(0, mid_h), slice(0, mid_w)),
        ProblemQuadrant.TOP_RIGHT: (slice(0, mid_h), slice(mid_w, w)),
        ProblemQuadrant.BOTTOM_LEFT: (slice(mid_h, h), slice(0, mid_w)),
        ProblemQuadrant.BOTTOM_RIGHT: (slice(mid_h, h), slice(mid_w, w)),
    }
    ys, xs = slices[quadrant]
    out[ys, xs] = cv2.GaussianBlur(out[ys, xs], (51, 51), 18)
    return out


def test_sharp_document_is_legible() -> None:
    doc = _make_sharp_document()
    res = check_legibility(doc, page_number=1)

    assert isinstance(res, LegibilityResponse)
    assert res.is_legible is True
    assert res.problem_quadrant is None
    assert res.blur_score >= LegibilityConfig().full_blur_threshold
    assert 50.0 <= res.brightness_score <= 245.0
    assert res.message_en
    assert res.message_kn


def test_fully_blurred_document_flags_full_page() -> None:
    doc = _make_sharp_document()
    blurred = cv2.GaussianBlur(doc, (51, 51), 18)
    res = check_legibility(blurred, page_number=1)

    assert res.is_legible is False
    assert res.problem_quadrant == ProblemQuadrant.FULL_PAGE
    assert res.blur_score < LegibilityConfig().full_blur_threshold
    assert "blur" in res.message_en.lower()
    assert res.message_kn


@pytest.mark.parametrize(
    "quadrant",
    [
        ProblemQuadrant.TOP_LEFT,
        ProblemQuadrant.TOP_RIGHT,
        ProblemQuadrant.BOTTOM_LEFT,
        ProblemQuadrant.BOTTOM_RIGHT,
    ],
)
def test_single_blurred_quadrant_is_localized(quadrant: ProblemQuadrant) -> None:
    doc = _make_sharp_document()
    partially_blurred = _blur_quadrant(doc, quadrant)
    res = check_legibility(partially_blurred, page_number=1)

    assert res.is_legible is False
    assert res.problem_quadrant == quadrant
    assert res.blur_score < LegibilityConfig().quadrant_blur_threshold
    assert res.message_en
    assert res.message_kn


def test_overexposed_document_flags_brightness_not_blur() -> None:
    overexposed = np.full((800, 600, 3), 252, dtype=np.uint8)
    res = check_legibility(overexposed)

    assert res.is_legible is False
    assert res.problem_quadrant == ProblemQuadrant.FULL_PAGE
    assert res.brightness_score > LegibilityConfig().max_brightness
    assert "bright" in res.message_en.lower() or "overexposed" in res.message_en.lower()
    assert res.message_kn


def test_underexposed_document_flags_darkness_not_blur() -> None:
    underexposed = np.full((800, 600, 3), 18, dtype=np.uint8)
    res = check_legibility(underexposed)

    assert res.is_legible is False
    assert res.problem_quadrant == ProblemQuadrant.FULL_PAGE
    assert res.brightness_score < LegibilityConfig().min_brightness
    assert "dark" in res.message_en.lower()
    assert res.message_kn


def test_grayscale_and_bgra_inputs_supported() -> None:
    doc_bgr = _make_sharp_document()
    doc_gray = cv2.cvtColor(doc_bgr, cv2.COLOR_BGR2GRAY)
    doc_bgra = cv2.cvtColor(doc_bgr, cv2.COLOR_BGR2BGRA)

    assert check_legibility(doc_gray).is_legible is True
    assert check_legibility(doc_bgra).is_legible is True


def test_bytes_and_path_helpers(tmp_path) -> None:
    doc = _make_sharp_document()
    ok, encoded = cv2.imencode(".png", doc)
    assert ok is True
    raw = encoded.tobytes()

    res_bytes = check_legibility_bytes(raw, page_number=2)
    assert res_bytes.is_legible is True

    img_path = tmp_path / "sharp_page.png"
    img_path.write_bytes(raw)
    res_path = check_legibility_path(img_path, page_number=2)
    assert res_path.is_legible is True


def test_invalid_inputs_raise_value_error(tmp_path) -> None:
    with pytest.raises(ValueError, match="empty"):
        check_legibility_bytes(b"")

    with pytest.raises(ValueError, match="decode"):
        check_legibility_bytes(b"not-an-image")

    with pytest.raises(ValueError, match="does not exist"):
        check_legibility_path(tmp_path / "missing.jpg")

    with pytest.raises(ValueError, match="too small"):
        check_legibility(np.zeros((10, 10, 3), dtype=np.uint8))

    with pytest.raises(ValueError, match="page_number"):
        check_legibility(_make_sharp_document(), page_number=0)

    with pytest.raises(ValueError, match="maximum allowed size"):
        check_legibility_bytes(b"0" * (MAX_IMAGE_BYTES + 1))


def test_legibility_accepts_jpeg_png_and_webp() -> None:
    import io
    from PIL import Image

    doc_rgb = cv2.cvtColor(_make_sharp_document(), cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(doc_rgb)

    for fmt in ("JPEG", "PNG", "WEBP"):
        buf = io.BytesIO()
        pil_img.save(buf, format=fmt)
        res = check_legibility_bytes(buf.getvalue(), page_number=1)
        assert res.is_legible is True, f"Expected {fmt} to be accepted as legible"


def test_legibility_rejects_bomb_unidentified_and_unsupported_formats(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import io
    from PIL import Image
    import app.legibility as leg_mod

    doc_rgb = cv2.cvtColor(_make_sharp_document(), cv2.COLOR_BGR2RGB)
    pil_img = Image.fromarray(doc_rgb)

    # Unsupported formats decodable by Pillow/OpenCV must be rejected BEFORE cv2.imdecode().
    for fmt in ("BMP", "GIF"):
        buf = io.BytesIO()
        pil_img.save(buf, format=fmt)
        with pytest.raises(ValueError, match="only JPEG, PNG, and WEBP"):
            check_legibility_bytes(buf.getvalue(), page_number=1)

    # Actual UnidentifiedImageError rejected before OpenCV.
    with pytest.raises(ValueError, match="decode"):
        check_legibility_bytes(b"not-a-valid-image-payload", page_number=1)

    # Actual Pillow DecompressionBombError converted to controlled ValueError.
    def _raise_bomb(*args, **kwargs):  # noqa: ANN002, ANN003
        raise Image.DecompressionBombError("simulated bomb")

    monkeypatch.setattr(Image, "open", _raise_bomb)
    with pytest.raises(ValueError, match="pixel count"):
        check_legibility_bytes(b"fake-bytes", page_number=1)

    monkeypatch.undo()
    # Excessive header dimension guard (above MAX_IMAGE_PIXELS).
    buf_png = io.BytesIO()
    pil_img.save(buf_png, format="PNG")
    monkeypatch.setattr(leg_mod, "MAX_IMAGE_PIXELS", 10_000)
    with pytest.raises(ValueError, match="pixel count"):
        check_legibility_bytes(buf_png.getvalue(), page_number=1)
