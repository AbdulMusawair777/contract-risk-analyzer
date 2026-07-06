import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from app.session import require_login, current_user
from core.document_processor import save_and_process_upload, DocumentError
from core.analysis_service import run_full_analysis, AnalysisError
from core.ai_engine import AIEngineError

st.set_page_config(page_title="Upload Document", page_icon="📤", layout="wide")
require_login()
user = current_user()

st.title("📤 Upload Document for Analysis")
st.markdown("Upload a contract, agreement, or legal document. Supported formats: **PDF, DOCX, TXT** (max 25MB).")

uploaded_file = st.file_uploader("Choose a file", type=["pdf", "docx", "txt"], label_visibility="collapsed")

if uploaded_file is not None:
    file_bytes = uploaded_file.getvalue()
    st.info(f"**{uploaded_file.name}** — {len(file_bytes) / 1024:.1f} KB")

    if st.button("Upload & Analyze", type="primary", use_container_width=True):
        progress = st.progress(0, text="Validating and saving document...")

        try:
            result = save_and_process_upload(user["id"], uploaded_file.name, file_bytes)
            progress.progress(35, text="Text extracted. Running AI analysis (this may take 20-40s)...")

            document_id = result["document_id"]

            try:
                analysis = run_full_analysis(document_id, user["id"])
                progress.progress(100, text="Analysis complete!")

                st.session_state["current_document_id"] = document_id
                st.session_state["current_analysis_id"] = analysis["id"]

                st.success("✅ Document analyzed successfully!")
                st.balloons()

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

                st.markdown("### Executive Summary")
                st.write(analysis.get("executive_summary") or "No summary available.")

                if st.button("View Full Analysis →", type="primary"):
                    st.switch_page("app/pages/3_History.py")

            except (AnalysisError, AIEngineError) as e:
                progress.progress(50, text="Analysis failed.")
                st.error(f"Document was uploaded but AI analysis failed: {e}")
                st.info(
                    "Your document is saved and you can retry analysis from the "
                    "Document History page once the issue is resolved."
                )

        except DocumentError as e:
            progress.progress(0, text="Upload failed.")
            st.error(f"Upload failed: {e}")
        except Exception as e:
            progress.progress(0, text="Unexpected error.")
            st.error(f"An unexpected error occurred: {e}")

st.divider()
with st.expander("ℹ️ What happens during analysis?"):
    st.markdown("""
    1. **Text extraction** — content is pulled from your PDF/DOCX/TXT file
    2. **Clause extraction** — contract type, parties, dates, and key clauses are identified
    3. **Risk detection** — missing clauses, high-risk conditions, ambiguous language, and red flags are flagged with confidence scores
    4. **Summarization** — an executive summary and recommended actions are generated
    5. **Semantic indexing** — your document becomes searchable by natural-language query
    """)
