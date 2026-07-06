import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from app.session import require_login, current_user
from core.document_processor import list_user_documents, get_document, delete_document, DocumentError
from core.analysis_service import get_analysis_for_document, run_full_analysis, AnalysisError
from core.report_generator import generate_pdf_report, generate_docx_report
from core.ai_engine import AIEngineError

st.set_page_config(page_title="Document History", page_icon="📁", layout="wide")
require_login()
user = current_user()

st.title("📁 Document History")

documents = list_user_documents(user["id"])

if not documents:
    st.info("You haven't uploaded any documents yet.")
    if st.button("📤 Upload Your First Document", type="primary"):
        st.switch_page("app/pages/1_Upload.py")
    st.stop()

status_icons = {"completed": "✅", "processing": "⏳", "failed": "❌", "pending": "🕐"}

doc_labels = [
    f"{status_icons.get(d['status'], '')} {d['filename']} — {d['upload_date'][:10]}"
    for d in documents
]
selected_idx = st.selectbox(
    "Select a document", range(len(documents)), format_func=lambda i: doc_labels[i]
)
selected_doc = documents[selected_idx]

col_a, col_b = st.columns([3, 1])
with col_b:
    if st.button("🗑️ Delete Document", use_container_width=True):
        try:
            delete_document(selected_doc["id"], user["id"])
            st.success("Document deleted.")
            st.rerun()
        except DocumentError as e:
            st.error(str(e))

if selected_doc["status"] == "failed":
    st.error("Text extraction failed for this document. It may be corrupted, password-protected, or an unsupported scan format.")
    st.stop()

if selected_doc["status"] != "completed":
    st.warning("This document is still processing.")
    st.stop()

analysis = get_analysis_for_document(selected_doc["id"])

if analysis is None:
    st.warning("This document has been uploaded but not yet analyzed.")
    if st.button("🤖 Run AI Analysis Now", type="primary"):
        with st.spinner("Analyzing document..."):
            try:
                analysis = run_full_analysis(selected_doc["id"], user["id"])
                st.rerun()
            except (AnalysisError, AIEngineError) as e:
                st.error(f"Analysis failed: {e}")
    st.stop()

# --- Analysis Display ---
st.divider()
score = analysis["overall_risk_score"]
risk_label = (
    "🟢 Low Risk" if score < 30 else
    "🟡 Moderate Risk" if score < 60 else
    "🟠 High Risk" if score < 80 else
    "🔴 Critical Risk"
)

col1, col2, col3 = st.columns(3)
col1.metric("Overall Risk Score", f"{score:.0f}/100", risk_label)
col2.metric("Contract Type", analysis.get("contract_type") or "Unknown")
col3.metric("Risks Found", len(analysis.get("findings", [])))

tab1, tab2, tab3, tab4 = st.tabs(["📋 Summary", "⚠️ Risk Findings", "📑 Clause Details", "📄 Export Report"])

with tab1:
    st.subheader("Executive Summary")
    st.write(analysis.get("executive_summary") or "Not available.")

    col_a, col_b = st.columns(2)
    with col_a:
        st.subheader("Key Obligations")
        obligations = analysis.get("key_obligations", [])
        if obligations:
            for o in obligations:
                st.markdown(f"- {o}")
        else:
            st.caption("None identified.")

        st.subheader("Important Dates")
        dates = analysis.get("important_dates", [])
        if dates:
            for d in dates:
                st.markdown(f"- {d}")
        else:
            st.caption("None identified.")

    with col_b:
        st.subheader("Important Clauses")
        clauses = analysis.get("important_clauses", [])
        if clauses:
            for c in clauses:
                st.markdown(f"- {c}")
        else:
            st.caption("None identified.")

        st.subheader("Recommended Actions")
        actions = analysis.get("recommended_actions", [])
        if actions:
            for a in actions:
                st.markdown(f"- ✅ {a}")
        else:
            st.caption("None identified.")

with tab2:
    findings = analysis.get("findings", [])
    if not findings:
        st.success("No specific risks were flagged by the AI system.")
    else:
        severity_colors = {"critical": "🔴", "high": "🟠", "medium": "🟡", "low": "🟢"}
        for f in findings:
            icon = severity_colors.get(f["severity"], "⚪")
            with st.expander(f"{icon} [{f['severity'].upper()}] {f['title']}  ·  {f['confidence_score']*100:.0f}% confidence"):
                st.write(f["description"])
                st.caption(f"Risk Type: {f['risk_type'].replace('_', ' ').title()}")
                if f.get("source_excerpt"):
                    st.markdown(f"> *\"{f['source_excerpt']}\"*")

with tab3:
    fields = [
        ("Contract Type", analysis.get("contract_type")),
        ("Parties", ", ".join(analysis.get("parties", [])) if analysis.get("parties") else None),
        ("Effective Date", analysis.get("effective_date")),
        ("Expiry Date", analysis.get("expiry_date")),
        ("Payment Terms", analysis.get("payment_terms")),
        ("Renewal Clause", analysis.get("renewal_clause")),
        ("Confidentiality Clause", analysis.get("confidentiality_clause")),
        ("Termination Clause", analysis.get("termination_clause")),
        ("Responsibilities", analysis.get("responsibilities")),
    ]
    for label, value in fields:
        st.markdown(f"**{label}**")
        st.write(value or "_Not identified in document_")
        st.markdown("")

with tab4:
    st.markdown("Generate a downloadable report containing the full risk assessment, clause analysis, and recommendations.")
    col_pdf, col_docx = st.columns(2)

    with col_pdf:
        if st.button("📄 Generate PDF Report", use_container_width=True):
            with st.spinner("Generating PDF..."):
                path = generate_pdf_report(selected_doc, analysis)
            with open(path, "rb") as f:
                st.download_button(
                    "⬇️ Download PDF Report", f, file_name=os.path.basename(path),
                    mime="application/pdf", use_container_width=True,
                )

    with col_docx:
        if st.button("📝 Generate DOCX Report", use_container_width=True):
            with st.spinner("Generating DOCX..."):
                path = generate_docx_report(selected_doc, analysis)
            with open(path, "rb") as f:
                st.download_button(
                    "⬇️ Download DOCX Report", f, file_name=os.path.basename(path),
                    mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    use_container_width=True,
                )
