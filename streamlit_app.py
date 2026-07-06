"""
AI-Powered Contract & Legal Document Risk Analyzer
Main entry point. Run with: streamlit run streamlit_app.py
"""
import os
import sys
from dotenv import load_dotenv

load_dotenv()

# Ensure project root is on the path regardless of the working directory
# Streamlit is launched from — avoids "ModuleNotFoundError: core" when run
# via `streamlit run app/../streamlit_app.py` style invocations on Windows.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import streamlit as st
from app.session import init_session, is_logged_in, login, logout, current_user
from core.auth import register_user, login_user, AuthError
from core.database import init_db

st.set_page_config(
    page_title="Contract Risk Analyzer",
    page_icon="⚖️",
    layout="wide",
    initial_sidebar_state="expanded",
)

init_db()
init_session()


def render_login_form():
    st.subheader("Log In")
    with st.form("login_form"):
        identifier = st.text_input("Username or Email")
        password = st.text_input("Password", type="password")
        submitted = st.form_submit_button("Log In", use_container_width=True, type="primary")

        if submitted:
            if not identifier or not password:
                st.error("Please enter both fields.")
            else:
                try:
                    user = login_user(identifier, password)
                    login(user)
                    st.rerun()
                except AuthError as e:
                    st.error(str(e))

    st.caption("Don't have an account?")
    if st.button("Create one", use_container_width=True):
        st.session_state["auth_view"] = "register"
        st.rerun()


def render_register_form():
    st.subheader("Create Account")
    with st.form("register_form"):
        full_name = st.text_input("Full Name")
        username = st.text_input("Username")
        email = st.text_input("Email")
        password = st.text_input("Password", type="password", help="At least 8 characters, with letters and numbers.")
        confirm_password = st.text_input("Confirm Password", type="password")
        submitted = st.form_submit_button("Register", use_container_width=True, type="primary")

        if submitted:
            if password != confirm_password:
                st.error("Passwords do not match.")
            else:
                try:
                    user = register_user(username, email, password, full_name)
                    st.success("Account created! You can now log in.")
                    st.session_state["auth_view"] = "login"
                    st.rerun()
                except AuthError as e:
                    st.error(str(e))

    st.caption("Already have an account?")
    if st.button("Log in instead", use_container_width=True):
        st.session_state["auth_view"] = "login"
        st.rerun()


def render_auth_gate():
    st.title("⚖️ AI Contract & Legal Document Risk Analyzer")
    st.markdown(
        "Automatically analyze contracts, detect risks, extract key clauses, "
        "and generate actionable insights — powered by AI."
    )
    col1, col2, col3 = st.columns([1, 1.2, 1])
    with col2:
        st.divider()
        if st.session_state["auth_view"] == "login":
            render_login_form()
        else:
            render_register_form()


def render_logged_in_home():
    user = current_user()
    st.title(f"Welcome back, {user.get('full_name') or user.get('username')} 👋")
    st.markdown(
        "Use the sidebar to navigate: upload a new contract for analysis, "
        "view your dashboard, browse document history, or (if you're an admin) "
        "manage the system."
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        if st.button("📤 Upload New Document", use_container_width=True, type="primary"):
            st.switch_page("app/pages/1_Upload.py")
    with col2:
        if st.button("📊 View Dashboard", use_container_width=True):
            st.switch_page("app/pages/2_Dashboard.py")
    with col3:
        if st.button("📁 Document History", use_container_width=True):
            st.switch_page("app/pages/3_History.py")

    st.divider()
    st.caption(
        f"Logged in as **{user['username']}** ({user['role']}) · "
        f"{user.get('email', '')}"
    )


def render_sidebar():
    with st.sidebar:
        st.markdown("### ⚖️ Contract Risk Analyzer")
        if is_logged_in():
            user = current_user()
            st.markdown(f"**{user.get('full_name') or user['username']}**")
            st.caption(f"Role: {user['role']}")
            st.divider()
            st.page_link("streamlit_app.py", label="🏠 Home")
            st.page_link("app/pages/1_Upload.py", label="📤 Upload Document")
            st.page_link("app/pages/2_Dashboard.py", label="📊 Dashboard")
            st.page_link("app/pages/3_History.py", label="📁 Document History")
            st.page_link("app/pages/4_Search.py", label="🔍 Semantic Search")
            st.page_link("app/pages/5_Profile.py", label="👤 Profile")
            if user["role"] == "admin":
                st.page_link("app/pages/6_Admin.py", label="🛠️ Admin Panel")
            st.divider()
            if st.button("Log Out", use_container_width=True):
                logout()
                st.rerun()
        else:
            st.caption("Please log in to continue.")


render_sidebar()

if not is_logged_in():
    render_auth_gate()
else:
    render_logged_in_home()
