import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
import pandas as pd
import plotly.express as px
from app.session import require_login, current_user
from core.analysis_service import get_dashboard_stats

st.set_page_config(page_title="Dashboard", page_icon="📊", layout="wide")
require_login()
user = current_user()

st.title("📊 AI Insights Dashboard")

stats = get_dashboard_stats(user_id=user["id"])

col1, col2, col3, col4 = st.columns(4)
col1.metric("Total Documents", stats["total_documents"])
col2.metric("Average Risk Score", f"{stats['average_risk_score']:.1f}/100")
col3.metric("High-Risk Documents", stats["high_risk_documents"])
col4.metric(
    "Most Common Risk",
    stats["frequent_risk_types"][0]["type"].replace("_", " ").title() if stats["frequent_risk_types"] else "None yet",
)

st.divider()

col_left, col_right = st.columns([1, 1])

with col_left:
    st.subheader("Frequently Detected Risk Types")
    if stats["frequent_risk_types"]:
        df = pd.DataFrame(stats["frequent_risk_types"])
        df["type"] = df["type"].str.replace("_", " ").str.title()
        fig = px.bar(df, x="count", y="type", orientation="h", color="count",
                     color_continuous_scale="Reds", labels={"count": "Occurrences", "type": ""})
        fig.update_layout(showlegend=False, height=350, margin=dict(l=0, r=0, t=10, b=0))
        st.plotly_chart(fig, use_container_width=True)
    else:
        st.info("No risk data yet — upload and analyze a document to see insights here.")

with col_right:
    st.subheader("Recent Processing History")
    if stats["recent_documents"]:
        df = pd.DataFrame(stats["recent_documents"])
        df["upload_date"] = pd.to_datetime(df["upload_date"]).dt.strftime("%Y-%m-%d %H:%M")
        df["overall_risk_score"] = df["overall_risk_score"].apply(
            lambda x: f"{x:.0f}" if pd.notna(x) else "—"
        )
        df = df.rename(columns={
            "filename": "Document", "upload_date": "Uploaded", "status": "Status", "overall_risk_score": "Risk Score"
        })
        st.dataframe(df[["Document", "Uploaded", "Status", "Risk Score"]], use_container_width=True, hide_index=True)
    else:
        st.info("No documents processed yet.")

st.divider()
if st.button("📤 Upload a New Document", type="primary"):
    st.switch_page("app/pages/1_Upload.py")
