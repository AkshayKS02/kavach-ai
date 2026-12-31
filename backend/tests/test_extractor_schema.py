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
