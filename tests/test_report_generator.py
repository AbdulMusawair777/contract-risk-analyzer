"""Tests for core/report_generator.py — PDF and DOCX export."""
import os
import pytest
import fitz
from docx import Document as DocxDocument

from core.report_generator import generate_pdf_report, generate_docx_report, get_reports_for_document
from core.document_processor import save_and_process_upload, get_document


@pytest.fixture
def sample_document(registered_user):
    result = save_and_process_upload(registered_user["id"], "report_test.txt", b"Sample contract text for reports.")
    return get_document(result["document_id"], user_id=registered_user["id"])


@pytest.fixture
def sample_analysis():
    return {
        "id": 1,
        "contract_type": "Non-Disclosure Agreement",
        "parties": ["Party A", "Party B"],
        "effective_date": "January 1, 2026",
        "expiry_date": "January 1, 2028",
        "payment_terms": "$10,000 upfront",
        "renewal_clause": "Does not auto-renew",
        "confidentiality_clause": "2-year obligation",
        "termination_clause": None,  # intentionally missing, to test the "not identified" path
        "responsibilities": "Both parties protect confidential info",
        "executive_summary": "A standard NDA.",
        "key_obligations": ["Pay upfront", "Maintain confidentiality"],
        "important_dates": ["Effective: Jan 1, 2026"],
        "important_clauses": ["Confidentiality"],
        "recommended_actions": ["Add termination clause"],
        "overall_risk_score": 62.5,
        "findings": [
            {"risk_type": "missing_clause", "title": "No Termination Clause",
             "description": "Missing entirely.", "severity": "high",
             "confidence_score": 0.89, "source_excerpt": None},
            {"risk_type": "legal_red_flag", "title": "No Dispute Resolution",
             "description": "No arbitration clause present.", "severity": "critical",
             "confidence_score": 0.95, "source_excerpt": "quoted excerpt"},
        ],
    }


def test_generate_pdf_report_creates_valid_file(sample_document, sample_analysis):
    path = generate_pdf_report(sample_document, sample_analysis)
    assert os.path.exists(path)
    assert os.path.getsize(path) > 0

    # Confirm it's actually a well-formed, readable PDF, not just bytes with a .pdf name
    doc = fitz.open(path)
    assert len(doc) >= 1
    full_text = "".join(page.get_text() for page in doc)
    assert "Non-Disclosure Agreement" in full_text
    assert "62" in full_text  # risk score appears somewhere
    doc.close()


def test_generate_pdf_report_handles_empty_findings(sample_document):
    analysis_no_findings = {
        "id": 2, "contract_type": "Simple Agreement", "parties": [], "effective_date": None,
        "expiry_date": None, "payment_terms": None, "renewal_clause": None,
        "confidentiality_clause": None, "termination_clause": None, "responsibilities": None,
        "executive_summary": "No issues found.", "key_obligations": [], "important_dates": [],
        "important_clauses": [], "recommended_actions": [], "overall_risk_score": 5.0, "findings": [],
    }
    path = generate_pdf_report(sample_document, analysis_no_findings)
    doc = fitz.open(path)
    full_text = "".join(page.get_text() for page in doc)
    assert "No specific risks were flagged" in full_text
    doc.close()


def test_generate_docx_report_creates_valid_file(sample_document, sample_analysis):
    path = generate_docx_report(sample_document, sample_analysis)
    assert os.path.exists(path)

    doc = DocxDocument(path)
    # Contract details are rendered into a table (doc.tables), not paragraphs —
    # so a thorough content check needs both, same as our own DOCX extraction
    # logic in document_processor.py.
    paragraph_text = "\n".join(p.text for p in doc.paragraphs)
    table_text = "\n".join(
        cell.text for table in doc.tables for row in table.rows for cell in row.cells
    )
    full_text = paragraph_text + "\n" + table_text

    assert "Non-Disclosure Agreement" in full_text
    assert "No Termination Clause" in paragraph_text


def test_reports_are_recorded_in_database(sample_document, sample_analysis):
    generate_pdf_report(sample_document, sample_analysis)
    generate_docx_report(sample_document, sample_analysis)

    reports = get_reports_for_document(sample_document["id"])
    formats = {r["format"] for r in reports}
    assert formats == {"pdf", "docx"}
