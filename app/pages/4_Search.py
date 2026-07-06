import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from app.session import require_login, current_user
from core.document_processor import list_user_documents
from core.semantic_search import search_document, search_across_all_documents
from core.ai_engine import answer_question, AIEngineError

st.set_page_config(page_title="Semantic Search", page_icon="🔍", layout="wide")
require_login()
user = current_user()

st.title("🔍 Semantic Search")
st.markdown("Ask natural-language questions about your documents — e.g. *\"Show payment terms\"* or *\"What are the termination conditions?\"*")

documents = [d for d in list_user_documents(user["id"]) if d["status"] == "completed"]

if not documents:
    st.info("Upload and analyze a document first to enable search.")
    st.stop()

scope = st.radio(
    "Search scope",
    ["All my documents", "Specific document"],
    horizontal=True,
)

selected_doc_id = None
if scope == "Specific document":
    labels = [d["filename"] for d in documents]
    idx = st.selectbox("Choose document", range(len(documents)), format_func=lambda i: labels[i])
    selected_doc_id = documents[idx]["id"]

query = st.text_input("Your question", placeholder="e.g. Show me the confidentiality clauses")

example_queries = ["Show payment terms", "Find confidentiality clauses", "What are the termination conditions?", "Show renewal policy"]
st.caption("Try: " + " · ".join(f"`{q}`" for q in example_queries))

if st.button("Search", type="primary") or query:
    if not query.strip():
        st.warning("Please enter a question.")
    else:
        with st.spinner("Searching..."):
            if scope == "Specific document":
                results = search_document(selected_doc_id, query, top_k=5)
            else:
                results = search_across_all_documents(user["id"], query, top_k=8)

        if not results:
            st.warning("No relevant content found.")
        else:
            with st.expander("📌 AI-Generated Answer", expanded=True):
                try:
                    chunks = [r["text"] for r in results[:5]]
                    answer = answer_question(query, chunks)
                    st.write(answer)
                except AIEngineError as e:
                    st.error(f"Could not generate an AI answer: {e}")

            st.subheader("Matching Excerpts")
            doc_lookup = {d["id"]: d["filename"] for d in documents}
            for r in results:
                similarity_pct = r["similarity_score"] * 100
                doc_label = f" — *{doc_lookup.get(r.get('document_id'), '')}*" if scope != "Specific document" else ""
                with st.container(border=True):
                    st.caption(f"Relevance: {similarity_pct:.0f}%{doc_label}")
                    st.write(r["text"])
