"""Safe structured logging and redaction helpers for the Kavach backend.

Guarantees:
- Explicitly configures the `app` logger at INFO (overridable via `LOG_LEVEL`) so
  operational events such as Gemini token usage actually reach stdout/stderr.
- Never attaches duplicate handlers across repeated `create_app()` invocations.
- Redacts API keys, Supabase JWTs / `sb_secret_` keys, Sarvam subscription keys,
  peppers, bearer tokens, signed URLs, and query strings.
- Strips ANSI escape sequences, newlines, tabs, and unsafe control characters to
  prevent log/terminal injection.
- Omits free-text upstream Gemini `exc.message` by default so echoed document
  excerpts or PII cannot enter logs.
"""

from __future__ import annotations

import logging
import os
import re
from typing import Iterable, Optional

_VALID_LOG_LEVELS = frozenset({"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"})
_KAVACH_HANDLER_ATTR = "_kavach_structured_handler"

_ANSI_ESCAPE_RE = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|[@-Z\\-_])")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_LINE_BREAK_TAB_RE = re.compile(r"[\r\n\t]+")

_BEARER_RE = re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/=-]+")
_JWT_RE = re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9._-]*")
_SB_KEY_RE = re.compile(r"\bsb_(?:secret|publishable)_[A-Za-z0-9._-]{8,}\b")
_GOOGLE_KEY_RE = re.compile(r"\bAIza[0-9A-Za-z_-]{20,}\b")
_GENERIC_SK_RE = re.compile(r"\bsk-[0-9A-Za-z_-]{16,}\b")
_KV_SECRET_RE = re.compile(
    r"(?i)\b([a-z0-9_-]*(?:api[_-]?subscription[_-]?key|api[_-]?key|x[_-]?api[_-]?key|"
    r"access[_-]?token|device[_-]?token|service[_-]?role[_-]?key|token|pepper|secret|"
    r"signature|sig|authorization))"
    r"(\s*[:=]\s*)([\"']?)[^\s\"',;&}]+\3"
)
# Redact query strings on both absolute http(s) URLs and relative paths.
_ABS_URL_QUERY_RE = re.compile(r"(https?://[^\s?#\"']+)[?]([^\s#\"']*)")
_REL_URL_QUERY_RE = re.compile(r"(/[A-Za-z0-9._~:/@!$&'()*+,;=-]+)[?]([^\s#\"']*)")


def resolve_log_level(raw: Optional[str] = None) -> int:
    """Parse `LOG_LEVEL` safely, defaulting to INFO on unset or invalid values."""
    value = (raw if raw is not None else os.getenv("LOG_LEVEL", "INFO")).strip().upper()
    if value not in _VALID_LOG_LEVELS:
        return logging.INFO
    return getattr(logging, value)


def configure_logging(level: Optional[str] = None) -> logging.Logger:
    """Idempotently configure the `app` package logger without duplicate handlers."""
    app_logger = logging.getLogger("app")
    resolved_level = resolve_log_level(level)
    app_logger.setLevel(resolved_level)

    root_has_handlers = bool(logging.getLogger().handlers)
    already_attached = any(
        getattr(handler, _KAVACH_HANDLER_ATTR, False) for handler in app_logger.handlers
    )

    if not already_attached and not root_has_handlers:
        handler = logging.StreamHandler()
        handler.setLevel(resolved_level)
        handler.setFormatter(
            logging.Formatter(
                fmt="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
                datefmt="%Y-%m-%dT%H:%M:%SZ",
            )
        )
        setattr(handler, _KAVACH_HANDLER_ATTR, True)
        app_logger.addHandler(handler)
        app_logger.propagate = False
    elif root_has_handlers:
        app_logger.propagate = True

    return app_logger


def redact_sensitive_text(
    text: Optional[str],
    *,
    secrets: Iterable[Optional[str]] = (),
    max_chars: int = 240,
) -> str:
    """Strip ANSI/control chars, prevent newline injection, redact secrets/URLs, and truncate."""
    if not text:
        return ""
    cleaned = str(text)
    cleaned = _ANSI_ESCAPE_RE.sub("", cleaned)
    cleaned = _LINE_BREAK_TAB_RE.sub(" ", cleaned)
    cleaned = _CONTROL_CHARS_RE.sub("", cleaned)
    cleaned = " ".join(cleaned.split())
    for secret in secrets:
        if secret and len(secret) >= 6 and secret in cleaned:
            cleaned = cleaned.replace(secret, "<REDACTED>")
    cleaned = _BEARER_RE.sub("Bearer <REDACTED>", cleaned)
    cleaned = _JWT_RE.sub("<REDACTED_JWT>", cleaned)
    cleaned = _SB_KEY_RE.sub("<REDACTED_KEY>", cleaned)
    cleaned = _GOOGLE_KEY_RE.sub("<REDACTED_KEY>", cleaned)
    cleaned = _GENERIC_SK_RE.sub("<REDACTED_KEY>", cleaned)
    cleaned = _ABS_URL_QUERY_RE.sub(r"\1?<REDACTED>", cleaned)
    cleaned = _REL_URL_QUERY_RE.sub(r"\1?<REDACTED>", cleaned)
    cleaned = _KV_SECRET_RE.sub(r"\1\2<REDACTED>", cleaned)
    if len(cleaned) > max_chars:
        return cleaned[: max_chars - 1].rstrip() + "…"
    return cleaned


_SAFE_STATUS_RE = re.compile(r"\A[A-Z][A-Z0-9_]{0,47}\Z")


def format_gemini_error_context(
    exc: Exception,
    *,
    api_key: Optional[str] = None,
    include_message: bool = False,
) -> dict[str, object]:
    """Extract sanitized diagnostic fields from a google-genai or network exception.

    Free-text `exc.message` is omitted by default (`include_message=False`) so
    upstream error messages that echo document excerpts or PII never reach logs.
    """
    exc_type = redact_sensitive_text(type(exc).__name__, secrets=(api_key,), max_chars=64)

    raw_code = getattr(exc, "code", None)
    code: Optional[int] = (
        raw_code if isinstance(raw_code, int) and not isinstance(raw_code, bool) else None
    )

    raw_status = getattr(exc, "status", None)
    status: Optional[str] = None
    if isinstance(raw_status, str) and _SAFE_STATUS_RE.match(raw_status):
        status = raw_status

    message = ""
    if include_message:
        raw_msg = getattr(exc, "message", None)
        message = (
            redact_sensitive_text(str(raw_msg), secrets=(api_key,), max_chars=160)
            if raw_msg
            else ""
        )

    return {
        "exc_type": exc_type,
        "code": code,
        "status": status,
        "message": message,
    }
