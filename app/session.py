"""
Session state helpers shared across Streamlit pages.
Centralizing this avoids the classic Streamlit bug where different pages
check for different session_state keys and silently treat a logged-in
user as logged-out (or vice versa) because of a typo or stale key.
"""
import streamlit as st


def init_session():
    defaults = {
        "user": None,
        "token": None,
        "current_document_id": None,
        "current_analysis_id": None,
        "auth_view": "login",
    }
    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def is_logged_in() -> bool:
    return st.session_state.get("user") is not None


def current_user() -> dict:
    return st.session_state.get("user")


def is_admin() -> bool:
    user = current_user()
    return bool(user) and user.get("role") == "admin"


def login(user: dict):
    st.session_state["user"] = user
    st.session_state["token"] = user.get("token")


def logout():
    for key in ["user", "token", "current_document_id", "current_analysis_id"]:
        st.session_state[key] = None
    st.session_state["auth_view"] = "login"


def require_login():
    """Call at the top of any page that needs auth. Stops rendering if not logged in."""
    init_session()
    if not is_logged_in():
        st.warning("Please log in to access this page.")
        st.stop()


def require_admin():
    require_login()
    if not is_admin():
        st.error("Admin access required.")
        st.stop()
