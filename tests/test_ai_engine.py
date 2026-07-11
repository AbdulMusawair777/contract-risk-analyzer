"""
Tests for core/ai_engine.py.

These tests stub out `_call_gemini` rather than hitting the real Google API —
this test suite validates OUR parsing/normalization/retry logic, not
Gemini's behavior, and running against a real API key would make tests
slow, flaky, and dependent on network access / quota.
"""
import json
import pytest
import core.ai_engine as ai_engine


def test_clean_json_response_strips_markdown_fences():
    raw = '```json\n{"a": 1}\n```'
    assert ai_engine._clean_json_response(raw) == '{"a": 1}'


def test_clean_json_response_strips_trailing_commas():
    raw = '{"a": 1, "b": [1, 2, 3,],}'
    cleaned = ai_engine._clean_json_response(raw)
    assert json.loads(cleaned) == {"a": 1, "b": [1, 2, 3]}


def test_parse_json_response_handles_valid_json():
    result = ai_engine._parse_json_response('{"x": 5}', context="test")
    assert result == {"x": 5}


def test_parse_json_response_raises_clear_error_on_unrecoverable_junk(monkeypatch):
    # Force the repair attempt to also fail, so we hit the final error path
    monkeypatch.setattr(ai_engine, "_call_gemini", lambda *a, **k: "still not json")
    with pytest.raises(ai_engine.AIEngineError, match="Failed to parse"):
        ai_engine._parse_json_response("definitely not json {{{", context="test")


def test_extract_clauses_fills_missing_fields_with_none(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({"contract_type": "Service Agreement", "parties": ["A", "B"]}),
    )
    result = ai_engine.extract_clauses("some contract text")
    assert result["contract_type"] == "Service Agreement"
    assert result["expiry_date"] is None
    assert result["renewal_clause"] is None


def test_detect_risks_clamps_out_of_range_score(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({"overall_risk_score": 250, "findings": []}),
    )
    result = ai_engine.detect_risks("text")
    assert result["overall_risk_score"] == 100.0


def test_detect_risks_clamps_negative_score(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({"overall_risk_score": -30, "findings": []}),
    )
    result = ai_engine.detect_risks("text")
    assert result["overall_risk_score"] == 0.0


def test_detect_risks_normalizes_invalid_enum_values(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({
            "overall_risk_score": 50,
            "findings": [{
                "risk_type": "not_a_real_type",
                "title": "Test",
                "description": "desc",
                "severity": "super_extreme",
                "confidence_score": 1.5,
            }],
        }),
    )
    result = ai_engine.detect_risks("text")
    finding = result["findings"][0]
    assert finding["risk_type"] == "legal_red_flag"  # safe fallback
    assert finding["severity"] == "medium"  # safe fallback
    assert finding["confidence_score"] == 1.0  # clamped


def test_detect_risks_filters_out_malformed_non_dict_findings(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({
            "overall_risk_score": 50,
            "findings": [
                {"risk_type": "missing_clause", "title": "Valid", "description": "d",
                 "severity": "low", "confidence_score": 0.5},
                "not a dict at all",
                42,
            ],
        }),
    )
    result = ai_engine.detect_risks("text")
    assert len(result["findings"]) == 1
    assert result["findings"][0]["title"] == "Valid"


def test_generate_summary_fills_missing_list_fields(monkeypatch):
    monkeypatch.setattr(
        ai_engine, "_call_gemini",
        lambda *a, **k: json.dumps({"executive_summary": "A summary."}),
    )
    result = ai_engine.generate_summary("text")
    assert result["executive_summary"] == "A summary."
    assert result["key_obligations"] == []
    assert result["recommended_actions"] == []


def test_configure_raises_when_api_key_missing(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ai_engine, "load_dotenv", lambda *a, **k: None)  # don't pick up a real .env from disk
    monkeypatch.setattr(ai_engine, "_configured", False)
    with pytest.raises(ai_engine.AIEngineError, match="GEMINI_API_KEY"):
        ai_engine._configure()


def test_configure_picks_up_key_set_after_a_failed_attempt(monkeypatch):
    """
    Regression test: GEMINI_API_KEY used to be read once and cached as a
    module-level constant at import time, so setting it *after* the first
    (failed) _configure() call would never be noticed without a full process
    restart. _configure() should now read the environment fresh each call.
    """
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(ai_engine, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(ai_engine, "_configured", False)
    monkeypatch.setattr(ai_engine.genai, "configure", lambda **k: None)  # avoid a real network call

    with pytest.raises(ai_engine.AIEngineError, match="GEMINI_API_KEY"):
        ai_engine._configure()

    monkeypatch.setenv("GEMINI_API_KEY", "a-key-that-shows-up-later")
    ai_engine._configure()  # should now succeed without needing a module reload
    assert ai_engine._configured is True


def test_get_model_name_defaults_when_env_var_unset(monkeypatch):
    monkeypatch.delenv("GEMINI_MODEL_NAME", raising=False)
    assert ai_engine._get_model_name() == ai_engine.DEFAULT_MODEL_NAME


def test_get_model_name_uses_env_override(monkeypatch):
    monkeypatch.setenv("GEMINI_MODEL_NAME", "gemini-some-future-model")
    assert ai_engine._get_model_name() == "gemini-some-future-model"


def test_call_gemini_uses_current_model_name_without_restart(monkeypatch):
    """
    Regression test for the same staleness class of bug as GEMINI_API_KEY:
    if the model gets deprecated mid-session, setting GEMINI_MODEL_NAME
    should take effect on the next call without needing a process restart.
    """
    monkeypatch.setattr(ai_engine, "_configured", True)  # skip API key setup for this test
    seen_model_names = []

    class _FakeModel:
        def __init__(self, name):
            seen_model_names.append(name)

        def generate_content(self, *a, **k):
            class _Resp:
                candidates = [object()]
                text = "{}"
            return _Resp()

    monkeypatch.setattr(ai_engine.genai, "GenerativeModel", _FakeModel)

    monkeypatch.delenv("GEMINI_MODEL_NAME", raising=False)
    ai_engine._call_gemini("prompt")
    assert seen_model_names[-1] == ai_engine.DEFAULT_MODEL_NAME

    monkeypatch.setenv("GEMINI_MODEL_NAME", "gemini-a-newer-model")
    ai_engine._call_gemini("prompt")
    assert seen_model_names[-1] == "gemini-a-newer-model"
