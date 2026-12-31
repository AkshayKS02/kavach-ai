"""Local OpenCV document legibility gate (blur, quadrant blur, brightness).

Zero external network or AI API calls.
"""

from __future__ import annotations

from dataclasses import dataclass
import io
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image, UnidentifiedImageError

from app.schemas import LegibilityResponse, ProblemQuadrant


MAX_IMAGE_BYTES = 25 * 1024 * 1024  # 25 MiB raw upload ceiling (compressed to <= 5 MB before Supabase Storage)
MAX_IMAGE_PIXELS = 40_000_000  # 40 MP decompression-bomb guard before full decode
_ALLOWED_IMAGE_FORMATS = frozenset({"JPEG", "PNG", "WEBP"})


@dataclass(frozen=True)
class LegibilityConfig:
    """Calibrated thresholds for mobile document photography."""

    full_blur_threshold: float = 80.0
    quadrant_blur_threshold: float = 65.0
    min_brightness: float = 50.0
    max_brightness: float = 245.0
    min_dimension: int = 20
    analysis_max_dim: int = 1600


_QUADRANT_MESSAGES: dict[ProblemQuadrant, tuple[str, str]] = {
    ProblemQuadrant.TOP_LEFT: (
        "Top-left region is blurry — retake clearly before scanning.",
        "ಮೇಲ್ಭಾಗ-ಎಡ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
    ),
    ProblemQuadrant.TOP_RIGHT: (
        "Top-right region is blurry — retake clearly before scanning.",
        "ಮೇಲ್ಭಾಗ-ಬಲ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
    ),
    ProblemQuadrant.BOTTOM_LEFT: (
        "Bottom-left region is blurry — retake clearly before scanning.",
        "ಕೆಳ-ಎಡ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
    ),
    ProblemQuadrant.BOTTOM_RIGHT: (
        "Bottom-right region is blurry — retake clearly before scanning.",
        "ಕೆಳ-ಬಲ ಭಾಗ ಮಸುಕಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
    ),
    ProblemQuadrant.FULL_PAGE: (
        "Page is blurry — hold steady and retake clearly before scanning.",
        "ಪುಟ ಮಸುಕಾಗಿದೆ — ಕೈ ಅಲ್ಲಾಡಿಸದೆ ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಸ್ಪಷ್ಟವಾಗಿ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
    ),
}

_UNDEREXPOSED_MSG = (
    "Photo is too dark — move to brighter light or turn on flash before scanning.",
    "ಫೋಟೋ ತುಂಬಾ ಕತ್ತಲಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡುವ ಮೊದಲು ಬೆಳಕಿರುವ ಜಾಗಕ್ಕೆ ಹೋಗಿ ಅಥವಾ ಫ್ಲ್ಯಾಶ್ ಆನ್ ಮಾಡಿ.",
)

_OVEREXPOSED_MSG = (
    "Photo is overexposed (too bright/glare) — avoid direct flash glare and retake.",
    "ಫೋಟೋದಲ್ಲಿ ಬೆಳಕು/ಹೊಳಪು ಹೆಚ್ಚಾಗಿದೆ — ನೇರ ಫ್ಲ್ಯಾಶ್ ಹೊಳಪನ್ನು ತಪ್ಪಿಸಿ ಮತ್ತೊಮ್ಮೆ ಫೋಟೋ ತೆಗೆಯಿರಿ.",
)

_CLEAR_MSG = (
    "Page is sharp and well-lit — ready to scan.",
    "ಪುಟ ಸ್ಪಷ್ಟವಾಗಿದೆ ಮತ್ತು ಬೆಳಕು ಸರಿಯಾಗಿದೆ — ಸ್ಕ್ಯಾನ್ ಮಾಡಲು ಸಿದ್ಧವಾಗಿದೆ.",
)


def _to_grayscale(image: np.ndarray, config: LegibilityConfig) -> np.ndarray:
    if not isinstance(image, np.ndarray) or image.size == 0:
        raise ValueError("image must be a non-empty numpy array")
    if image.ndim not in (2, 3):
        raise ValueError(f"unsupported image dimensions: {image.ndim}")

    h, w = image.shape[:2]
    if h < config.min_dimension or w < config.min_dimension:
        raise ValueError(
            f"image dimensions ({w}x{h}) are too small; minimum is "
            f"{config.min_dimension}x{config.min_dimension}"
        )

    if image.ndim == 2:
        gray = image
    elif image.shape[2] == 1:
        gray = image[:, :, 0]
    elif image.shape[2] == 3:
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    elif image.shape[2] == 4:
        gray = cv2.cvtColor(image, cv2.COLOR_BGRA2GRAY)
    else:
        raise ValueError(f"unsupported channel count: {image.shape[2]}")

    if gray.dtype != np.uint8:
        gray = np.clip(gray, 0, 255).astype(np.uint8)

    max_side = max(gray.shape[0], gray.shape[1])
    if max_side > config.analysis_max_dim:
        scale = config.analysis_max_dim / float(max_side)
        new_w = max(config.min_dimension, int(round(gray.shape[1] * scale)))
        new_h = max(config.min_dimension, int(round(gray.shape[0] * scale)))
        gray = cv2.resize(gray, (new_w, new_h), interpolation=cv2.INTER_AREA)

    return gray


def _laplacian_variance(region: np.ndarray) -> float:
    return float(cv2.Laplacian(region, cv2.CV_64F).var())


def check_legibility(
    image: np.ndarray,
    page_number: int = 1,
    config: Optional[LegibilityConfig] = None,
) -> LegibilityResponse:
    """Evaluate blur and lighting across the full page and 4 quadrants.

    `blur_score` semantics:
    - For `is_legible=True`, `problem_quadrant=full_page` blur, and exposure
      failures (`underexposed`/`overexposed`), `blur_score` is the **full-frame**
      Laplacian variance.
    - When a single quadrant fails (`top_left`, `top_right`, `bottom_left`,
      `bottom_right`), `blur_score` is the **worst quadrant's** Laplacian variance.
    """
    if page_number < 1:
        raise ValueError("page_number must be >= 1")

    cfg = config or LegibilityConfig()
    gray = _to_grayscale(image, cfg)

    blur_score = _laplacian_variance(gray)
    brightness_score = float(np.mean(gray))

    # Evaluate extreme exposure before blur so solid white/black frames are not
    # misclassified as focus blur due to zero edge variance.
    if brightness_score < cfg.min_brightness:
        return LegibilityResponse(
            is_legible=False,
            blur_score=round(blur_score, 2),
            brightness_score=round(brightness_score, 2),
            problem_quadrant=ProblemQuadrant.FULL_PAGE,
            message_en=_UNDEREXPOSED_MSG[0],
            message_kn=_UNDEREXPOSED_MSG[1],
        )

    if brightness_score > cfg.max_brightness:
        return LegibilityResponse(
            is_legible=False,
            blur_score=round(blur_score, 2),
            brightness_score=round(brightness_score, 2),
            problem_quadrant=ProblemQuadrant.FULL_PAGE,
            message_en=_OVEREXPOSED_MSG[0],
            message_kn=_OVEREXPOSED_MSG[1],
        )

    h, w = gray.shape
    mid_h = h // 2
    mid_w = w // 2
    quadrant_scores: dict[ProblemQuadrant, float] = {
        ProblemQuadrant.TOP_LEFT: _laplacian_variance(gray[:mid_h, :mid_w]),
        ProblemQuadrant.TOP_RIGHT: _laplacian_variance(gray[:mid_h, mid_w:]),
        ProblemQuadrant.BOTTOM_LEFT: _laplacian_variance(gray[mid_h:, :mid_w]),
        ProblemQuadrant.BOTTOM_RIGHT: _laplacian_variance(gray[mid_h:, mid_w:]),
    }

    blurry_quadrants = {
        quad: score
        for quad, score in quadrant_scores.items()
        if score < cfg.quadrant_blur_threshold
    }

    if blur_score < cfg.full_blur_threshold or len(blurry_quadrants) >= 3:
        msg_en, msg_kn = _QUADRANT_MESSAGES[ProblemQuadrant.FULL_PAGE]
        return LegibilityResponse(
            is_legible=False,
            blur_score=round(blur_score, 2),
            brightness_score=round(brightness_score, 2),
            problem_quadrant=ProblemQuadrant.FULL_PAGE,
            message_en=msg_en,
            message_kn=msg_kn,
        )

    if blurry_quadrants:
        worst_quadrant = min(blurry_quadrants, key=lambda q: blurry_quadrants[q])
        worst_score = blurry_quadrants[worst_quadrant]
        msg_en, msg_kn = _QUADRANT_MESSAGES[worst_quadrant]
        return LegibilityResponse(
            is_legible=False,
            blur_score=round(worst_score, 2),
            brightness_score=round(brightness_score, 2),
            problem_quadrant=worst_quadrant,
            message_en=msg_en,
            message_kn=msg_kn,
        )

    return LegibilityResponse(
        is_legible=True,
        blur_score=round(blur_score, 2),
        brightness_score=round(brightness_score, 2),
        problem_quadrant=None,
        message_en=_CLEAR_MSG[0],
        message_kn=_CLEAR_MSG[1],
    )


def check_legibility_bytes(
    data: bytes,
    page_number: int = 1,
    config: Optional[LegibilityConfig] = None,
) -> LegibilityResponse:
    """Decode raw image bytes via OpenCV and evaluate legibility."""
    if not data:
        raise ValueError("image bytes are empty")
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError(
            f"image payload exceeds maximum allowed size ({MAX_IMAGE_BYTES} bytes)"
        )
    # Validate format and header dimensions before OpenCV decodes to guard against
    # decompression bombs and unsupported formats.
    try:
        with Image.open(io.BytesIO(data)) as header_img:
            img_format = (header_img.format or "").upper()
            width, height = header_img.size
    except Image.DecompressionBombError as exc:
        raise ValueError("image dimensions exceed maximum allowed pixel count") from exc
    except UnidentifiedImageError as exc:
        raise ValueError(
            "could not decode unsupported or invalid image format; "
            "only JPEG, PNG, and WEBP are accepted"
        ) from exc

    if img_format not in _ALLOWED_IMAGE_FORMATS:
        raise ValueError(
            "could not decode unsupported or invalid image format; "
            "only JPEG, PNG, and WEBP are accepted"
        )
    if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
        raise ValueError("image dimensions exceed maximum allowed pixel count")

    buffer = np.frombuffer(data, dtype=np.uint8)
    decoded = cv2.imdecode(buffer, cv2.IMREAD_UNCHANGED)
    if decoded is None:
        raise ValueError("could not decode image bytes")
    return check_legibility(decoded, page_number=page_number, config=config)


def check_legibility_path(
    path: str | Path,
    page_number: int = 1,
    config: Optional[LegibilityConfig] = None,
) -> LegibilityResponse:
    """Read an image file from disk and evaluate legibility."""
    file_path = Path(path)
    if not file_path.is_file():
        raise ValueError(f"image file does not exist: {file_path}")
    return check_legibility_bytes(file_path.read_bytes(), page_number=page_number, config=config)
