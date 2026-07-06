import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
import pandas as pd
from app.session import require_admin, current_user
from core.auth import list_all_users, set_user_active, set_user_role, AuthError
from core.document_processor import list_all_documents, admin_delete_document, DocumentError
from core.analysis_service import get_dashboard_stats
from core.database import get_connection

st.set_page_config(page_title="Admin Panel", page_icon="🛠️", layout="wide")
require_admin()
admin_user = current_user()

st.title("🛠️ Admin Panel")

tab1, tab2, tab3, tab4 = st.tabs(["📊 System Stats", "👥 Manage Users", "📁 All Documents", "📜 System Logs"])

with tab1:
    stats = get_dashboard_stats(user_id=None)  # None = system-wide
    col1, col2, col3 = st.columns(3)
    col1.metric("Total Documents (All Users)", stats["total_documents"])
    col2.metric("System Average Risk Score", f"{stats['average_risk_score']:.1f}/100")
    col3.metric("High-Risk Documents", stats["high_risk_documents"])

    with get_connection() as conn:
        total_users = conn.execute("SELECT COUNT(*) as c FROM users").fetchone()["c"]
        active_users = conn.execute("SELECT COUNT(*) as c FROM users WHERE is_active = 1").fetchone()["c"]
        admin_count = conn.execute("SELECT COUNT(*) as c FROM users WHERE role = 'admin'").fetchone()["c"]

    col4, col5, col6 = st.columns(3)
    col4.metric("Total Users", total_users)
    col5.metric("Active Users", active_users)
    col6.metric("Admins", admin_count)

    st.subheader("Frequently Detected Risks (System-Wide)")
    if stats["frequent_risk_types"]:
        df = pd.DataFrame(stats["frequent_risk_types"])
        df["type"] = df["type"].str.replace("_", " ").str.title()
        st.bar_chart(df.set_index("type"))
    else:
        st.caption("No risk data yet.")

with tab2:
    st.subheader("User Management")
    users = list_all_users()

    for u in users:
        with st.container(border=True):
            col1, col2, col3, col4 = st.columns([2, 2, 1.5, 1.5])
            with col1:
                st.markdown(f"**{u['full_name'] or u['username']}**")
                st.caption(f"@{u['username']} · {u['email']}")
            with col2:
                st.caption(f"Joined: {u['created_at'][:10]}")
                st.caption(f"Last login: {u['last_login'][:10] if u['last_login'] else 'Never'}")
            with col3:
                new_role = st.selectbox(
                    "Role", ["user", "admin"], index=0 if u["role"] == "user" else 1,
                    key=f"role_{u['id']}", label_visibility="collapsed",
                    disabled=(u["id"] == admin_user["id"]),
                )
                if new_role != u["role"]:
                    try:
                        set_user_role(admin_user, u["id"], new_role)
                        st.rerun()
                    except AuthError as e:
                        st.error(str(e))
            with col4:
                is_active = bool(u["is_active"])
                label = "🟢 Active" if is_active else "🔴 Suspended"
                if st.button(label, key=f"active_{u['id']}", use_container_width=True,
                             disabled=(u["id"] == admin_user["id"])):
                    try:
                        set_user_active(admin_user, u["id"], not is_active)
                        st.rerun()
                    except AuthError as e:
                        st.error(str(e))

with tab3:
    st.subheader("All Uploaded Documents")
    docs = list_all_documents()
    if docs:
        for d in docs:
            with st.container(border=True):
                col1, col2, col3, col4, col5 = st.columns([2.5, 1.5, 1.2, 1.5, 1])
                col1.markdown(f"**{d['filename']}**")
                col2.caption(f"By: {d['username']}")
                col3.caption(d['file_type'].upper())
                col4.caption(d['upload_date'][:16].replace('T', ' '))
                status_icon = {"completed": "✅", "processing": "⏳", "failed": "❌", "pending": "🕐"}.get(d['status'], '')
                col5_container = col5.container()
                if col5_container.button(f"🗑️ Delete", key=f"admin_del_{d['id']}", use_container_width=True):
                    try:
                        admin_delete_document(admin_user["id"], d["id"])
                        st.success(f"Deleted '{d['filename']}'")
                        st.rerun()
                    except DocumentError as e:
                        st.error(str(e))
    else:
        st.info("No documents uploaded yet.")

with tab4:
    st.subheader("Recent System Logs")
    with get_connection() as conn:
        logs = conn.execute(
            """SELECT sl.timestamp, u.username, sl.action, sl.details
               FROM system_logs sl LEFT JOIN users u ON sl.user_id = u.id
               ORDER BY sl.timestamp DESC LIMIT 200"""
        ).fetchall()

    if logs:
        df = pd.DataFrame([dict(r) for r in logs])
        df["timestamp"] = pd.to_datetime(df["timestamp"]).dt.strftime("%Y-%m-%d %H:%M:%S")
        df["username"] = df["username"].fillna("system")
        df = df.rename(columns={"timestamp": "Time", "username": "User", "action": "Action", "details": "Details"})
        st.dataframe(df, use_container_width=True, hide_index=True, height=500)
    else:
        st.info("No logs recorded yet.")
