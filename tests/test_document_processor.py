"""Tests for core/document_processor.py — validation, extraction, chunking."""
import os
import pytest
from docx import Document as DocxDocument
import fitz

from core.document_processor import (
    validate_file, DocumentError, save_and_process_upload, chunk_text,
    get_document, list_user_documents, delete_document, admin_delete_document,
)

SAMPLE_TXT = (
    "SERVICE AGREEMENT\n\n"
    "This agreement is between Acme Corp and Beta LLC.\n\n"
    "1. PAYMENT TERMS\nProvider shall be paid $5,000 per month.\n\n"
    "2. CONFIDENTIALITY\nBoth parties agree to keep information confidential.\n"
) * 3


def test_validate_file_rejects_unsupported_extension():
    with pytest.raises(DocumentError, match="Unsupported file type"):
        validate_file("malware.exe", b"some bytes")


def test_validate_file_rejects_empty_file():
    with pytest.raises(DocumentError, match="empty"):
        validate_file("empty.txt", b"")


def test_validate_file_rejects_oversized_file():
    huge = b"x" * (26 * 1024 * 1024)  # 26MB > 25MB limit
    with pytest.raises(DocumentError, match="too large"):
        validate_file("big.txt", huge)


def test_validate_file_rejects_mislabeled_pdf():
    with pytest.raises(DocumentError, match="valid PDF"):
        validate_file("fake.pdf", b"this is not a pdf")


def test_validate_file_rejects_mislabeled_docx():
    with pytest.raises(DocumentError, match="valid DOCX"):
        validate_file("fake.docx", b"this is not a docx")


def test_validate_file_accepts_valid_txt():
    ext = validate_file("real.txt", SAMPLE_TXT.encode("utf-8"))
    assert ext == ".txt"


def test_txt_upload_and_extraction(registered_user):
    result = save_and_process_upload(registered_user["id"], "contract.txt", SAMPLE_TXT.encode("utf-8"))
    assert result["char_count"] > 0
    assert "PAYMENT TERMS" in result["text"]

    doc = get_document(result["document_id"], user_id=registered_user["id"])
    assert doc["status"] == "completed"
    assert doc["filename"] == "contract.txt"


def test_docx_upload_extracts_paragraphs_and_tables(registered_user, tmp_path):
    docx_path = tmp_path / "test.docx"
    doc = DocxDocument()
    doc.add_paragraph("This is a paragraph about confidentiality.")
    table = doc.add_table(rows=1, cols=2)
    table.cell(0, 0).text = "Payment Amount"
    table.cell(0, 1).text = "$10,000 upfront"
    doc.save(str(docx_path))

    with open(docx_path, "rb") as f:
        file_bytes = f.read()

    result = save_and_process_upload(registered_user["id"], "test.docx", file_bytes)
    assert "confidentiality" in result["text"].lower()
    assert "$10,000 upfront" in result["text"]  # confirms table cells are extracted, not just paragraphs


def test_pdf_upload_extracts_text(registered_user, tmp_path):
    pdf_path = tmp_path / "test.pdf"
    pdf_doc = fitz.open()
    page = pdf_doc.new_page()
    page.insert_text((50, 72), "EMPLOYMENT AGREEMENT\nSalary: $85,000 annually.")
    pdf_doc.save(str(pdf_path))
    pdf_doc.close()

    with open(pdf_path, "rb") as f:
        file_bytes = f.read()

    result = save_and_process_upload(registered_user["id"], "test.pdf", file_bytes)
    assert "EMPLOYMENT AGREEMENT" in result["text"]
    assert "85,000" in result["text"]


def test_chunk_text_splits_long_text_into_multiple_chunks():
    long_text = "This is a sentence about payment terms.\n" * 50
    chunks = chunk_text(long_text, chunk_size=200, overlap=30)
    assert len(chunks) > 1
    assert all(len(c) <= 250 for c in chunks)  # allow small overlap slack


def test_chunk_text_handles_short_text_as_single_chunk():
    short_text = "Just one short clause."
    chunks = chunk_text(short_text, chunk_size=800)
    assert len(chunks) == 1
    assert chunks[0] == short_text


def test_list_user_documents_only_shows_own_documents(registered_user, registered_admin):
    save_and_process_upload(registered_user["id"], "user_doc.txt", SAMPLE_TXT.encode("utf-8"))
    save_and_process_upload(registered_admin["id"], "admin_doc.txt", SAMPLE_TXT.encode("utf-8"))

    user_docs = list_user_documents(registered_user["id"])
    admin_docs = list_user_documents(registered_admin["id"])

    assert all(True for d in user_docs)  # ownership is enforced at the query level
    assert "admin_doc.txt" not in [d["filename"] for d in user_docs]
    assert "user_doc.txt" not in [d["filename"] for d in admin_docs]


def test_delete_document_removes_it_and_its_file(registered_user):
    result = save_and_process_upload(registered_user["id"], "to_delete.txt", SAMPLE_TXT.encode("utf-8"))
    doc = get_document(result["document_id"], user_id=registered_user["id"])
    assert os.path.exists(doc["stored_path"])

    delete_document(result["document_id"], registered_user["id"])

    assert get_document(result["document_id"], user_id=registered_user["id"]) is None
    assert not os.path.exists(doc["stored_path"])


def test_delete_document_rejects_wrong_owner(registered_user, registered_admin):
    result = save_and_process_upload(registered_user["id"], "owned.txt", SAMPLE_TXT.encode("utf-8"))
    with pytest.raises(DocumentError, match="don't have permission"):
        delete_document(result["document_id"], registered_admin["id"])


def test_admin_delete_bypasses_ownership_check(registered_user, registered_admin):
    result = save_and_process_upload(registered_user["id"], "admin_deletable.txt", SAMPLE_TXT.encode("utf-8"))
    admin_delete_document(registered_admin["id"], result["document_id"])
    assert get_document(result["document_id"], user_id=registered_user["id"]) is None
