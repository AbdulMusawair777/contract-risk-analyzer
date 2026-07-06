"""
Tests for core/analysis_service.py — the pipeline that ties extraction,
risk detection, summarization, and persistence together.

Stubs the AI engine functions and the embedding model (imported lazily inside
core.semantic_search) so this test runs fast and offline, exercising our
orchestration/persistence logic rather than any external model.
"""
import json
import numpy as np
import pytest

import core.analysis_service as analysis_service
import core.semantic_search as semantic_search
from core.document_processor import save_and_process_upload

SAMPLE_TEXT = "SERVICE AGREEMENT between Acme Corp and Beta LLC. Payment: $5,000/month."


class _FakeEmbeddingModel:
    def encode(self, texts, show_progress_bar=False, convert_to_numpy=True):
        rng = np.random.RandomState(42)
        return rng.rand(len(texts), 384).astype(np.float32)


@pytest.fixture(autouse=True)
def stub_ai_and_embeddings(monkeypatch):
    monkeypatch.setattr(analysis_service, "extract_clauses", lambda text: {
        "contract_type": "Service Agreement", "parties": ["Acme Corp", "Beta LLC"],
        "effective_date": "2026-01-01", "expiry_date": None, "payment_terms": "$5,000/month",
        "renewal_clause": "Auto-renews annually", "confidentiality_clause": "3 year term",
        "termination_clause": "30 days notice", "responsibilities": "Standard obligations",
    })
    monkeypatch.setattr(analysis_service, "detect_risks", lambda text: {
        "overall_risk_score": 55.0,
        "findings": [
            {"risk_type": "high_risk_condition", "title": "Auto-renewal risk", "description": "desc",
             "severity": "medium", "confidence_score": 0.8, "source_excerpt": "auto-renews"},
            {"risk_type": "missing_clause", "title": "No liability cap", "description": "desc2",
             "severity": "high", "confidence_score": 0.9, "source_excerpt": None},
        ],
    })
    monkeypatch.setattr(analysis_service, "generate_summary", lambda text: {
        "executive_summary": "A standard service agreement.",
        "key_obligations": ["Pay monthly fee"], "important_dates": ["2026-01-01"],
        "important_clauses": ["Renewal"], "recommended_actions": ["Review renewal terms"],
    })
    monkeypatch.setattr(semantic_search, "_model", _FakeEmbeddingModel())


def test_run_full_analysis_persists_all_fields(registered_user):
    upload = save_and_process_upload(registered_user["id"], "test.txt", SAMPLE_TEXT.encode("utf-8"))
    analysis = analysis_service.run_full_analysis(upload["document_id"], registered_user["id"])

    assert analysis["contract_type"] == "Service Agreement"
    assert analysis["parties"] == ["Acme Corp", "Beta LLC"]
    assert analysis["overall_risk_score"] == 55.0
    assert len(analysis["findings"]) == 2


def test_run_full_analysis_orders_findings_by_severity(registered_user):
    upload = save_and_process_upload(registered_user["id"], "test2.txt", SAMPLE_TEXT.encode("utf-8"))
    analysis = analysis_service.run_full_analysis(upload["document_id"], registered_user["id"])

    severities = [f["severity"] for f in analysis["findings"]]
    # 'high' should be ordered before 'medium' per the CASE WHEN in the SQL query
    assert severities.index("high") < severities.index("medium")


def test_get_analysis_for_document_returns_latest(registered_user):
    upload = save_and_process_upload(registered_user["id"], "test3.txt", SAMPLE_TEXT.encode("utf-8"))
    analysis_service.run_full_analysis(upload["document_id"], registered_user["id"])

    fetched = analysis_service.get_analysis_for_document(upload["document_id"])
    assert fetched is not None
    assert fetched["contract_type"] == "Service Agreement"


def test_run_full_analysis_raises_for_nonexistent_document(registered_user):
    with pytest.raises(analysis_service.AnalysisError, match="not found"):
        analysis_service.run_full_analysis(999999, registered_user["id"])


def test_dashboard_stats_scoped_to_user(registered_user, registered_admin):
    upload = save_and_process_upload(registered_user["id"], "stats_test.txt", SAMPLE_TEXT.encode("utf-8"))
    analysis_service.run_full_analysis(upload["document_id"], registered_user["id"])

    user_stats = analysis_service.get_dashboard_stats(user_id=registered_user["id"])
    admin_stats = analysis_service.get_dashboard_stats(user_id=registered_admin["id"])

    assert user_stats["total_documents"] >= 1
    assert admin_stats["total_documents"] == 0  # admin hasn't uploaded anything themselves


def test_dashboard_stats_system_wide_when_no_user_filter(registered_user):
    upload = save_and_process_upload(registered_user["id"], "sysstats.txt", SAMPLE_TEXT.encode("utf-8"))
    analysis_service.run_full_analysis(upload["document_id"], registered_user["id"])

    system_stats = analysis_service.get_dashboard_stats(user_id=None)
    assert system_stats["total_documents"] >= 1
    assert any(r["type"] == "high_risk_condition" for r in system_stats["frequent_risk_types"])
