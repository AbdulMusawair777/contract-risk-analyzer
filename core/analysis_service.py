"""
Orchestrates the full AI analysis pipeline for a document:
extraction -> risk detection -> summarization -> semantic indexing -> persistence.

Kept separate from ai_engine.py (pure AI calls) and database.py (pure storage)
so each module has one responsibility and the pipeline order is visible
in one place.
"""
import json
from datetime import datetime, timezone

from core.database import get_connection, init_db, log_action
from core.ai_engine import extract_clauses, detect_risks, generate_summary, AIEngineError
from core.semantic_search import index_document
from core.document_processor import get_document


class AnalysisError(Exception):
    pass


def run_full_analysis(document_id: int, user_id: int) -> dict:
    init_db()
    doc = get_document(document_id, user_id)
    if doc is None:
        raise AnalysisError("Document not found.")
    if doc["status"] != "completed":
        raise AnalysisError("Document text extraction has not completed successfully yet.")
    if not doc["raw_text"]:
        raise AnalysisError("Document has no extracted text to analyze.")

    text = doc["raw_text"]

    try:
        extraction = extract_clauses(text)
        risk = detect_risks(text)
        summary = generate_summary(text)
    except AIEngineError as e:
        log_action(user_id, "analysis_failed", {"document_id": document_id, "error": str(e)})
        raise AnalysisError(str(e))

    # Semantic indexing is best-effort — if embedding generation fails,
    # we still want the analysis itself to succeed and be saved.
    try:
        index_document(document_id, text)
    except Exception as e:
        log_action(user_id, "indexing_failed", {"document_id": document_id, "error": str(e)})

    with get_connection() as conn:
        cur = conn.execute(
            """INSERT INTO analyses (
                document_id, contract_type, parties, effective_date, expiry_date,
                payment_terms, renewal_clause, confidentiality_clause, termination_clause,
                responsibilities, executive_summary, key_obligations, important_dates,
                important_clauses, recommended_actions, overall_risk_score, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                document_id,
                extraction.get("contract_type"),
                json.dumps(extraction.get("parties", [])),
                extraction.get("effective_date"),
                extraction.get("expiry_date"),
                extraction.get("payment_terms"),
                extraction.get("renewal_clause"),
                extraction.get("confidentiality_clause"),
                extraction.get("termination_clause"),
                extraction.get("responsibilities"),
                summary.get("executive_summary"),
                json.dumps(summary.get("key_obligations", [])),
                json.dumps(summary.get("important_dates", [])),
                json.dumps(summary.get("important_clauses", [])),
                json.dumps(summary.get("recommended_actions", [])),
                risk.get("overall_risk_score", 0.0),
                datetime.now(timezone.utc).isoformat(),
            ),
        )
        analysis_id = cur.lastrowid

        for finding in risk.get("findings", []):
            conn.execute(
                """INSERT INTO risk_findings (
                    analysis_id, risk_type, title, description, severity,
                    confidence_score, source_excerpt
                ) VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    analysis_id,
                    finding["risk_type"],
                    finding["title"],
                    finding["description"],
                    finding["severity"],
                    finding["confidence_score"],
                    finding.get("source_excerpt"),
                ),
            )

    log_action(user_id, "analysis_completed", {"document_id": document_id, "analysis_id": analysis_id})

    return get_analysis(analysis_id)


def get_analysis(analysis_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute("SELECT * FROM analyses WHERE id = ?", (analysis_id,)).fetchone()
        if row is None:
            return None
        findings = conn.execute(
            "SELECT * FROM risk_findings WHERE analysis_id = ? ORDER BY "
            "CASE severity WHEN 'critical' THEN 0 WHEN 'high' THEN 1 WHEN 'medium' THEN 2 ELSE 3 END",
            (analysis_id,),
        ).fetchall()

    analysis = dict(row)
    for json_field in ["parties", "key_obligations", "important_dates", "important_clauses", "recommended_actions"]:
        try:
            analysis[json_field] = json.loads(analysis[json_field]) if analysis[json_field] else []
        except (json.JSONDecodeError, TypeError):
            analysis[json_field] = []

    analysis["findings"] = [dict(f) for f in findings]
    return analysis


def get_analysis_for_document(document_id: int) -> dict:
    with get_connection() as conn:
        row = conn.execute(
            "SELECT id FROM analyses WHERE document_id = ? ORDER BY created_at DESC LIMIT 1",
            (document_id,),
        ).fetchone()
    if row is None:
        return None
    return get_analysis(row["id"])


def get_dashboard_stats(user_id: int = None) -> dict:
    """
    If user_id is provided, scopes to that user's documents.
    If None, returns system-wide stats (admin view).
    """
    with get_connection() as conn:
        if user_id is not None:
            doc_filter = "WHERE d.user_id = ?"
            params = (user_id,)
        else:
            doc_filter = ""
            params = ()

        total_docs = conn.execute(
            f"SELECT COUNT(*) as c FROM documents d {doc_filter}", params
        ).fetchone()["c"]

        avg_risk_row = conn.execute(
            f"""SELECT AVG(a.overall_risk_score) as avg_risk FROM analyses a
                JOIN documents d ON a.document_id = d.id {doc_filter}""",
            params,
        ).fetchone()
        avg_risk = round(avg_risk_row["avg_risk"], 1) if avg_risk_row["avg_risk"] is not None else 0.0

        high_risk_docs = conn.execute(
            f"""SELECT COUNT(*) as c FROM analyses a
                JOIN documents d ON a.document_id = d.id {doc_filter}
                {"AND" if doc_filter else "WHERE"} a.overall_risk_score >= 60""",
            params,
        ).fetchone()["c"]

        risk_type_rows = conn.execute(
            f"""SELECT rf.risk_type, COUNT(*) as c FROM risk_findings rf
                JOIN analyses a ON rf.analysis_id = a.id
                JOIN documents d ON a.document_id = d.id {doc_filter}
                GROUP BY rf.risk_type ORDER BY c DESC""",
            params,
        ).fetchall()

        recent_docs = conn.execute(
            f"""SELECT d.id, d.filename, d.upload_date, d.status, a.overall_risk_score
                FROM documents d LEFT JOIN analyses a ON a.document_id = d.id {doc_filter}
                ORDER BY d.upload_date DESC LIMIT 10""",
            params,
        ).fetchall()

    return {
        "total_documents": total_docs,
        "average_risk_score": avg_risk,
        "high_risk_documents": high_risk_docs,
        "frequent_risk_types": [{"type": r["risk_type"], "count": r["c"]} for r in risk_type_rows],
        "recent_documents": [dict(r) for r in recent_docs],
    }
