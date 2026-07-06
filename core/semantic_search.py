"""
Semantic search over document clauses using sentence-transformers embeddings
and FAISS for similarity search. Embeddings are cached per-document in SQLite
as BLOBs to avoid recomputing on every search.

The sentence-transformer model is loaded lazily and cached at module level —
loading it eagerly at import time would slow every Streamlit rerun even when
semantic search isn't used in that run.
"""
import numpy as np
import faiss

from core.database import get_connection, init_db
from core.document_processor import chunk_text

_model = None


def _get_model():
    global _model
    if _model is None:
        # Imported lazily: sentence-transformers pulls in torch, which is a
        # heavy import cost we don't want to pay unless search is actually used.
        from sentence_transformers import SentenceTransformer
        _model = SentenceTransformer("all-MiniLM-L6-v2")
    return _model


def index_document(document_id: int, text: str):
    """Chunks a document's text, embeds each chunk, and stores them."""
    init_db()
    model = _get_model()
    chunks = chunk_text(text)

    if not chunks:
        return

    embeddings = model.encode(chunks, show_progress_bar=False, convert_to_numpy=True)

    with get_connection() as conn:
        # Clear any prior indexing for this doc (e.g. re-analysis) before inserting
        conn.execute("DELETE FROM clause_chunks WHERE document_id = ?", (document_id,))
        for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
            conn.execute(
                "INSERT INTO clause_chunks (document_id, chunk_index, text, embedding) VALUES (?, ?, ?, ?)",
                (document_id, i, chunk, emb.astype(np.float32).tobytes()),
            )


def _load_document_chunks(document_id: int):
    with get_connection() as conn:
        rows = conn.execute(
            "SELECT chunk_index, text, embedding FROM clause_chunks WHERE document_id = ? ORDER BY chunk_index",
            (document_id,),
        ).fetchall()
    return rows


def search_document(document_id: int, query: str, top_k: int = 5) -> list:
    """
    Returns the top_k most semantically similar chunks to the query,
    ranked by cosine similarity (via normalized L2 in FAISS).
    """
    rows = _load_document_chunks(document_id)
    if not rows:
        return []

    model = _get_model()
    query_embedding = model.encode([query], convert_to_numpy=True).astype(np.float32)
    faiss.normalize_L2(query_embedding)

    embeddings = np.array(
        [np.frombuffer(r["embedding"], dtype=np.float32) for r in rows]
    )
    faiss.normalize_L2(embeddings)

    dim = embeddings.shape[1]
    index = faiss.IndexFlatIP(dim)  # inner product on normalized vectors = cosine similarity
    index.add(embeddings)

    k = min(top_k, len(rows))
    scores, indices = index.search(query_embedding, k)

    results = []
    for score, idx in zip(scores[0], indices[0]):
        if idx == -1:
            continue
        results.append({
            "text": rows[idx]["text"],
            "chunk_index": rows[idx]["chunk_index"],
            "similarity_score": float(score),
        })
    return results


def search_across_all_documents(user_id: int, query: str, top_k: int = 10) -> list:
    """Search across every document belonging to a user (used by the dashboard-level search)."""
    with get_connection() as conn:
        doc_ids = [
            r["id"] for r in conn.execute(
                "SELECT id FROM documents WHERE user_id = ? AND status = 'completed'", (user_id,)
            ).fetchall()
        ]

    all_results = []
    for doc_id in doc_ids:
        for res in search_document(doc_id, query, top_k=3):
            res["document_id"] = doc_id
            all_results.append(res)

    all_results.sort(key=lambda r: r["similarity_score"], reverse=True)
    return all_results[:top_k]
