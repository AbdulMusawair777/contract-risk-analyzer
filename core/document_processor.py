"""
Document upload, validation, and text extraction.
Supports PDF, DOCX, and TXT. Uses PyMuPDF (fitz) for PDF text extraction
since it's more robust than pypdf for real-world contract scans with
mixed encoding, and falls back to pypdf if fitz fails on a given file.
"""
import os
import uuid
import tempfile
from datetime import datetime, timezone

import fitz  # PyMuPDF
from pypdf import PdfReader
from docx import Document as DocxDocument

from core.database import get_connection, init_db, log_action

ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt"}
MAX_FILE_SIZE_MB = 25
UPLOAD_DIR = os.environ.get("UPLOAD_DIR", "data/uploads")


class DocumentError(Exception):
    pass


def _safe_upload_dir():
    """
    Resolve the upload directory cross-platform. Using tempfile.gettempdir()
    style resolution (rather than a hardcoded /tmp) avoids the Windows path
    issue where a hardcoded unix temp path silently fails.
    """
    if os.path.isabs(UPLOAD_DIR):
        path = UPLOAD_DIR
    else:
        path = os.path.join(os.getcwd(), UPLOAD_DIR)
    os.makedirs(path, exist_ok=True)
    return path


def validate_file(filename: str, file_bytes: bytes):
    ext = os.path.splitext(filename)[1].lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise DocumentError(f"Unsupported file type '{ext}'. Allowed: PDF, DOCX, TXT.")

    size_mb = len(file_bytes) / (1024 * 1024)
    if size_mb > MAX_FILE_SIZE_MB:
        raise DocumentError(f"File too large ({size_mb:.1f}MB). Max size is {MAX_FILE_SIZE_MB}MB.")

    if len(file_bytes) == 0:
        raise DocumentError("Uploaded file is empty.")

    # Basic magic-byte sanity checks to catch mislabeled files
    if ext == ".pdf" and not file_bytes.startswith(b"%PDF"):
        raise DocumentError("File has a .pdf extension but doesn't look like a valid PDF.")
    if ext == ".docx" and not file_bytes.startswith(b"PK"):
        raise DocumentError("File has a .docx extension but doesn't look like a valid DOCX (zip) file.")

    return ext


def extract_text_pdf(file_path: str) -> str:
    text_parts = []
    try:
        with fitz.open(file_path) as doc:
            for page in doc:
                text_parts.append(page.get_text())
        text = "\n".join(text_parts).strip()
        if text:
            return text
    except Exception:
        pass  # fall through to pypdf

    # Fallback extraction path
    try:
        reader = PdfReader(file_path)
        text_parts = [page.extract_text() or "" for page in reader.pages]
        text = "\n".join(text_parts).strip()
        if not text:
            raise DocumentError(
                "Could not extract text from this PDF. It may be a scanned image — "
                "OCR support is required for scanned documents."
            )
        return text
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError(f"Failed to read PDF: {e}")


def extract_text_docx(file_path: str) -> str:
    try:
        doc = DocxDocument(file_path)
        parts = [p.text for p in doc.paragraphs]
        # Also pull table cell text — contracts frequently put payment
        # schedules and terms in tables rather than paragraphs.
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    if cell.text.strip():
                        parts.append(cell.text)
        text = "\n".join(p for p in parts if p.strip())
        if not text.strip():
            raise DocumentError("This DOCX file appears to contain no readable text.")
        return text
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError(f"Failed to read DOCX: {e}")


def extract_text_txt(file_path: str) -> str:
    encodings = ["utf-8", "utf-8-sig", "latin-1", "cp1252"]
    for enc in encodings:
        try:
            with open(file_path, "r", encoding=enc) as f:
                text = f.read()
            if text.strip():
                return text
        except (UnicodeDecodeError, UnicodeError):
            continue
    raise DocumentError("Could not decode this text file with any supported encoding.")


def extract_text(file_path: str, ext: str) -> str:
    if ext == ".pdf":
        return extract_text_pdf(file_path)
    elif ext == ".docx":
        return extract_text_docx(file_path)
    elif ext == ".txt":
        return extract_text_txt(file_path)
    else:
        raise DocumentError(f"Unsupported extension: {ext}")


def save_and_process_upload(user_id: int, filename: str, file_bytes: bytes) -> dict:
    """
    Validates, saves to disk, extracts text, and records the document.
    Uses a temp-then-rename pattern so a half-written file never gets
    referenced by the DB if extraction fails partway.
    """
    init_db()
    ext = validate_file(filename, file_bytes)

    upload_dir = _safe_upload_dir()
    unique_name = f"{uuid.uuid4().hex}{ext}"
    final_path = os.path.join(upload_dir, unique_name)

    # Write via a temp file in the same directory, then atomically move,
    # avoiding partial files on crash and avoiding cross-device rename
    # issues that occur if the temp dir and upload dir are on different drives.
    fd, tmp_path = tempfile.mkstemp(dir=upload_dir, suffix=ext)
    try:
        with os.fdopen(fd, "wb") as tmp_f:
            tmp_f.write(file_bytes)
        os.replace(tmp_path, final_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise

    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO documents (user_id, filename, stored_path, file_type, file_size, upload_date, status)
               VALUES (?, ?, ?, ?, ?, ?, 'processing')""",
            (user_id, filename, final_path, ext.lstrip("."), len(file_bytes), datetime.now(timezone.utc).isoformat()),
        )
        document_id = cur.lastrowid

    try:
        text = extract_text(final_path, ext)
    except DocumentError as e:
        with get_connection() as conn:
            conn.execute("UPDATE documents SET status = 'failed' WHERE id = ?", (document_id,))
        log_action(user_id, "document_extraction_failed", {"document_id": document_id, "error": str(e)})
        raise

    with get_connection() as conn:
        conn.execute(
            "UPDATE documents SET raw_text = ?, status = 'completed' WHERE id = ?",
            (text, document_id),
        )

    log_action(user_id, "document_uploaded", {"document_id": document_id, "filename": filename})

    return {
        "document_id": document_id,
        "filename": filename,
        "file_type": ext.lstrip("."),
        "text": text,
        "char_count": len(text),
    }


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 150) -> list:
    """
    Simple sliding-window chunker for semantic search indexing.
    Splits on paragraph boundaries where possible to keep clauses intact.
    """
    paragraphs = [p.strip() for p in text.split("\n") if p.strip()]
    chunks, current = [], ""

    for para in paragraphs:
        if len(current) + len(para) + 1 <= chunk_size:
            current = f"{current}\n{para}".strip()
        else:
            if current:
                chunks.append(current)
            if len(para) > chunk_size:
                for i in range(0, len(para), chunk_size - overlap):
                    chunks.append(para[i:i + chunk_size])
                current = ""
            else:
                current = para

    if current:
        chunks.append(current)

    return chunks if chunks else [text[:chunk_size]]


def get_document(document_id: int, user_id: int = None) -> dict:
    with get_connection() as conn:
        if user_id is not None:
            row = conn.execute(
                "SELECT * FROM documents WHERE id = ? AND user_id = ?", (document_id, user_id)
            ).fetchone()
        else:
            row = conn.execute("SELECT * FROM documents WHERE id = ?", (document_id,)).fetchone()
    return dict(row) if row else None


def list_user_documents(user_id: int) -> list:
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT id, filename, file_type, file_size, upload_date, status FROM documents "
            "WHERE user_id = ? ORDER BY upload_date DESC",
            (user_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def list_all_documents() -> list:
    with get_connection() as conn:
        rows = conn.execute(
            """SELECT d.id, d.filename, d.file_type, d.file_size, d.upload_date, d.status, u.username
               FROM documents d JOIN users u ON d.user_id = u.id
               ORDER BY d.upload_date DESC"""
        ).fetchall()
    return [dict(r) for r in rows]


def delete_document(document_id: int, user_id: int):
    doc = get_document(document_id, user_id)
    if doc is None:
        raise DocumentError("Document not found or you don't have permission to delete it.")
    with get_connection() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    if os.path.exists(doc["stored_path"]):
        os.remove(doc["stored_path"])
    log_action(user_id, "document_deleted", {"document_id": document_id})


def admin_delete_document(admin_user_id: int, document_id: int):
    """
    Admin-privileged delete that bypasses the owner check in delete_document().
    Used by the Admin Panel's document management tab, where an admin may
    need to remove any user's document (e.g. policy violation, storage cleanup).
    """
    doc = get_document(document_id, user_id=None)
    if doc is None:
        raise DocumentError("Document not found.")
    with get_connection() as conn:
        conn.execute("DELETE FROM documents WHERE id = ?", (document_id,))
    if os.path.exists(doc["stored_path"]):
        os.remove(doc["stored_path"])
    log_action(admin_user_id, "admin_document_deleted", {"document_id": document_id, "owner_id": doc["user_id"]})
