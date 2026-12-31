"""Regression tests for Gemini structured-output schema compatibility."""

from __future__ import annotations

from pydantic import ValidationError
import pytest

from app.extractor import _GeminiLeasePayload, _GeminiQuotePayload, _QUOTE_PROMPT
from app.rules.models import CounterpartyRole, SupplierQuoteExtraction


def _find_key_recursive(obj: object, target_key: str) -> list[object]:
    hits: list[object] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k == target_key:
                hits.append(v)
            hits.extend(_find_key_recursive(v, target_key))
    elif isinstance(obj, list):
        for item in obj:
            hits.extend(_find_key_recursive(item, target_key))
    return hits


def test_gemini_lease_payload_converts_through_t_schema() -> None:
    from google.genai import _transformers as t

    schema = t.t_schema(None, _GeminiLeasePayload)
    assert schema is not None
    assert "lease_term_months" in schema.properties
    assert schema.properties["lease_term_months"].minimum == 1


def test_gemini_quote_payload_converts_through_t_schema() -> None:
    from google.genai import _transformers as t

    schema = t.t_schema(None, _GeminiQuotePayload)
    assert schema is not None
    assert "quoted_amount" in schema.properties


def test_lease_payload_json_schema_uses_minimum_not_exclusive_minimum() -> None:
    json_schema = _GeminiLeasePayload.model_json_schema()
    lease_term_prop = json_schema["properties"]["lease_term_months"]
    assert lease_term_prop.get("minimum") == 1
    assert "exclusiveMinimum" not in lease_term_prop
    assert _find_key_recursive(json_schema, "exclusiveMinimum") == []


def test_quote_payload_json_schema_has_no_exclusive_minimum() -> None:
    json_schema = _GeminiQuotePayload.model_json_schema()
    assert _find_key_recursive(json_schema, "exclusiveMinimum") == []


def test_lease_term_months_rejects_zero() -> None:
    with pytest.raises(ValidationError):
        _GeminiLeasePayload(base_monthly_rent=25000.0, lease_term_months=0)


def test_lease_term_months_accepts_one() -> None:
    payload = _GeminiLeasePayload(base_monthly_rent=25000.0, lease_term_months=1)
    assert payload.lease_term_months == 1


def test_user_role_defaults_to_unknown_and_preserves_enum_values() -> None:
    assert [r.value for r in CounterpartyRole] == ["buyer", "supplier", "unknown"]
    assert _GeminiQuotePayload(quoted_amount=1000.0).user_role == CounterpartyRole.UNKNOWN
    assert SupplierQuoteExtraction(quoted_amount=1000.0).user_role == CounterpartyRole.UNKNOWN


def test_quote_prompt_clarifies_user_role_interpretation() -> None:
    lower = _QUOTE_PROMPT.lower()
    assert "user_role" in lower
    assert "app user" in lower
    assert "issuer" in lower
    assert "unknown" in lower
    assert "explicit evidence" in lower


def test_gemini_timeout_setting_default() -> None:
    from app.config import Settings

    assert Settings().gemini_timeout_ms == 60_000


def test_load_settings_parses_gemini_timeout_ms(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.config import load_settings

    monkeypatch.setenv("GEMINI_TIMEOUT_MS", "45000")
    assert load_settings().gemini_timeout_ms == 45_000

    for invalid in ("", "abc", "0", "-5"):
        monkeypatch.setenv("GEMINI_TIMEOUT_MS", invalid)
        assert load_settings().gemini_timeout_ms == 60_000


def test_extract_document_passes_timeout_ms_to_genai_client(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import logging
    from types import SimpleNamespace
    from google import genai
    from app.config import Settings
    from app.extractor import ImageInput, extract_document
    from app.schemas import DocType

    captured: dict[str, object] = {}

    class _FakeModels:
        def generate_content(self, **kwargs):  # noqa: ANN003, ANN202
            captured["generate_kwargs"] = kwargs
            return SimpleNamespace(
                model_version="gemini-3.5-flash-lite",
                usage_metadata=SimpleNamespace(
                    prompt_token_count=123,
                    candidates_token_count=45,
                    total_token_count=168,
                ),
                text='{"title":"Test Lease","base_monthly_rent":20000}',
            )

    class _FakeClient:
        def __init__(self, *, api_key=None, http_options=None):  # noqa: ANN001
            captured["api_key"] = api_key
            captured["http_options"] = http_options
            self.models = _FakeModels()

    monkeypatch.setattr(genai, "Client", _FakeClient)
    secret_marker = "dummy-test-key-never-log-999"
    settings = Settings(
        mock_ai=False,
        gemini_api_key=secret_marker,
        gemini_timeout_ms=45_000,
    )

    with caplog.at_level(logging.INFO, logger="app.extractor"):
        result = extract_document(
            [ImageInput(data=b"\xff\xd8\xff\xe0", content_type="image/jpeg", page_number=1)],
            doc_type=DocType.SHOP_LEASE,
            settings=settings,
        )

    assert result.title == "Test Lease"
    assert captured["http_options"] is not None
    assert captured["http_options"].timeout == 45_000
    assert "prompt_tokens=123" in caplog.text
    assert "output_tokens=45" in caplog.text
    assert "total_tokens=168" in caplog.text
    assert secret_marker not in caplog.text
