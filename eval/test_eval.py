"""Focused offline verification tests for eval/run_eval.py."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys

import httpx
import pytest

_EVAL_DIR = Path(__file__).resolve().parent
_EXAMPLE_GT = _EVAL_DIR / "ground_truth.example.json"
_RUN_EVAL_PATH = _EVAL_DIR / "run_eval.py"


def _load_run_eval():
    spec = importlib.util.spec_from_file_location("kavach_run_eval", _RUN_EVAL_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules["kavach_run_eval"] = module
    spec.loader.exec_module(module)
    return module


def _block_live_http(monkeypatch: pytest.MonkeyPatch) -> None:
    def _forbidden(self, request):  # noqa: ANN001
        raise AssertionError(f"Unexpected live outbound HTTP request to {request.url}")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", _forbidden)


def test_ground_truth_example_validates_as_synthetic() -> None:
    mod = _load_run_eval()
    raw = json.loads(_EXAMPLE_GT.read_text(encoding="utf-8"))
    dataset = mod.GroundTruthDataset.model_validate(raw)
    assert dataset.is_synthetic_example is True
    assert len(dataset.samples) == 2
    assert {s.doc_type.value for s in dataset.samples} == {"shop_lease", "supplier_quote"}
    assert all(s.synthetic is True for s in dataset.samples)


def test_mock_run_schema_honest_labeling_and_zero_network(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    _block_live_http(monkeypatch)
    mod = _load_run_eval()
    out_file = tmp_path / "results.json"

    exit_code = mod.main(
        [
            "--ground-truth",
            str(_EXAMPLE_GT),
            "--output",
            str(out_file),
            "--mock",
        ]
    )
    assert exit_code == 0

    captured = capsys.readouterr()
    assert mod.MOCK_BANNER in captured.out
    assert "Baseline plain LLM (mock)" in captured.out
    assert "MODE: LIVE LLM BENCHMARK" not in captured.out

    payload = json.loads(out_file.read_text(encoding="utf-8"))
    assert payload["mode"] == "mock"
    assert payload["is_live_llm_benchmark"] is False
    assert payload["tts_mode"] == "mock"
    assert payload["sample_count"] == 2
    assert payload["is_synthetic_example"] is True

    metrics = payload["metrics"]
    assert set(metrics.keys()) == {
        "financial_accuracy",
        "omission_catch_rate",
        "trap_detection",
        "latency_ms",
        "baseline_latency_ms",
        "baseline_error_count",
    }
    assert metrics["baseline_error_count"] == 0
    assert metrics["financial_accuracy"]["overall"]["accuracy_pct"] == 100.0
    assert metrics["financial_accuracy"]["handwritten_subset"]["total"] == 1
    assert metrics["financial_accuracy"]["handwritten_subset"]["matched"] == 1
    assert metrics["financial_accuracy"]["handwritten_subset"]["override_flags_matched"] == 1
    assert metrics["omission_catch_rate"]["kavach_deterministic"]["total"] == 6
    assert metrics["omission_catch_rate"]["kavach_deterministic"]["caught"] == 6
    assert metrics["omission_catch_rate"]["baseline_plain_llm"]["caught"] < 6

    for stage in ("legibility", "extractor", "rules", "tts", "total"):
        row = metrics["latency_ms"][stage]
        assert row["n"] == 2
        assert row["p50_ms"] >= 0
        assert row["p95_ms"] >= row["p50_ms"]


def test_mode_resolution_prevents_accidental_live_calls() -> None:
    mod = _load_run_eval()

    # --mock always forces mock even if MOCK_AI=false and key present
    cfg_forced = mod.resolve_eval_mode(
        force_mock=True,
        environ={"MOCK_AI": "false", "GEMINI_API_KEY": "dummy-key"},
    )
    assert cfg_forced.requested_live is False
    assert cfg_forced.settings.gemini_api_key is None

    # Unset MOCK_AI stays safely in mock even when key is present
    cfg_unset = mod.resolve_eval_mode(
        force_mock=False,
        environ={"GEMINI_API_KEY": "dummy-key"},
    )
    assert cfg_unset.requested_live is False
    assert cfg_unset.warning is not None

    # MOCK_AI=true stays in mock
    cfg_true = mod.resolve_eval_mode(
        force_mock=False,
        environ={"MOCK_AI": "true", "GEMINI_API_KEY": "dummy-key"},
    )
    assert cfg_true.requested_live is False

    # MOCK_AI=false with missing key falls back to mock
    cfg_no_key = mod.resolve_eval_mode(
        force_mock=False,
        environ={"MOCK_AI": "false", "GEMINI_API_KEY": ""},
    )
    assert cfg_no_key.requested_live is False
    assert cfg_no_key.warning is not None

    # Live only when --mock omitted, MOCK_AI explicitly false, and key present
    cfg_live = mod.resolve_eval_mode(
        force_mock=False,
        environ={"MOCK_AI": "false", "GEMINI_API_KEY": "dummy-key"},
    )
    assert cfg_live.requested_live is True


def test_values_exact_match_and_percentile_helpers() -> None:
    mod = _load_run_eval()

    assert mod.values_exact_match(25000, 25000.0) is True
    assert mod.values_exact_match(25000, 22000) is False
    assert mod.values_exact_match(None, None) is True
    assert mod.values_exact_match(None, 0) is False
    assert mod.values_exact_match(True, 1) is False
    assert mod.values_exact_match(False, 0) is False
    assert mod.values_exact_match("Unspecified", "unspecified") is True

    assert mod.percentile_ms([], 50) is None
    assert mod.percentile_ms([12.5], 50) == 12.5
    assert mod.percentile_ms([12.5], 95) == 12.5
    assert mod.percentile_ms([10.0, 20.0], 50) == 15.0
    assert mod.percentile_ms([10.0, 20.0], 95) == 19.5
    assert mod.percentile_ms([10.0, 20.0, 30.0, 40.0, 50.0], 50) == 30.0


def test_aggregate_mode_never_marks_mixed_or_mock_as_live() -> None:
    mod = _load_run_eval()
    assert mod._aggregate_mode([{"extractor_is_mock": False, "baseline_is_mock": False}]) == (
        "live",
        True,
    )
    assert mod._aggregate_mode([{"extractor_is_mock": False, "baseline_is_mock": True}]) == (
        "mock",
        False,
    )
    assert mod._aggregate_mode([{"extractor_is_mock": True, "baseline_is_mock": False}]) == (
        "mock",
        False,
    )


def test_load_sample_images_blocks_path_traversal(tmp_path: Path) -> None:
    mod = _load_run_eval()
    dataset_dir = tmp_path / "dataset"
    dataset_dir.mkdir()
    secret = tmp_path / "secret.jpg"
    secret.write_bytes(b"not-allowed")

    sample = mod.GroundTruthSample(
        sample_id="traversal-test",
        title="Traversal Test",
        doc_type="shop_lease",
        image_files=["../secret.jpg"],
    )
    with pytest.raises(ValueError, match="escapes dataset directory"):
        mod.load_sample_images(sample, dataset_dir=dataset_dir, allow_synthetic=False)


def test_duplicate_expected_ids_are_deduplicated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _block_live_http(monkeypatch)
    mod = _load_run_eval()
    raw = json.loads(_EXAMPLE_GT.read_text(encoding="utf-8"))
    raw["samples"] = [raw["samples"][1]]
    raw["samples"][0]["expected_omissions"] = [
        "quote-unspecified-gst",
        "quote-unspecified-gst",
        "quote-missing-damaged-return-window",
    ]
    raw["samples"][0]["expected_trap_ids"] = [
        "quote-payment-over-45-review",
        "quote-payment-over-45-review",
    ]
    gt_path = tmp_path / "gt_dups.json"
    gt_path.write_text(json.dumps(raw), encoding="utf-8")

    results, _ = mod.run_evaluation(ground_truth_path=gt_path, force_mock=True)
    assert results["metrics"]["omission_catch_rate"]["kavach_deterministic"]["total"] == 2
    assert results["metrics"]["omission_catch_rate"]["kavach_deterministic"]["catch_rate_pct"] == 100.0
    assert results["metrics"]["trap_detection"]["kavach_deterministic"]["total"] == 1
    assert results["metrics"]["trap_detection"]["kavach_deterministic"]["catch_rate_pct"] == 100.0
