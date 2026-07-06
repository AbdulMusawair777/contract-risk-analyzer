import os
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

import streamlit as st
from app.session import require_login, current_user, login
from core.auth import update_profile, change_password, get_user_by_id, AuthError

st.set_page_config(page_title="Profile", page_icon="👤", layout="centered")
require_login()
user = current_user()

st.title("👤 User Profile")

st.subheader("Account Details")
col1, col2 = st.columns(2)
col1.metric("Username", user["username"])
col2.metric("Role", user["role"].title())
st.caption(f"Member since {user.get('created_at', '')[:10]}")

st.divider()

st.subheader("Update Profile")
with st.form("profile_form"):
    full_name = st.text_input("Full Name", value=user.get("full_name") or "")
    email = st.text_input("Email", value=user.get("email") or "")
    submitted = st.form_submit_button("Save Changes", type="primary")

    if submitted:
        try:
            updated = update_profile(user["id"], full_name=full_name, email=email)
            updated["token"] = user.get("token")
            login(updated)
            st.success("Profile updated successfully.")
            st.rerun()
        except AuthError as e:
            st.error(str(e))

st.divider()

st.subheader("Change Password")
with st.form("password_form"):
    old_password = st.text_input("Current Password", type="password")
    new_password = st.text_input("New Password", type="password")
    confirm_password = st.text_input("Confirm New Password", type="password")
    submitted_pw = st.form_submit_button("Change Password", type="primary")

    if submitted_pw:
        if new_password != confirm_password:
            st.error("New passwords do not match.")
        elif not old_password or not new_password:
            st.error("Please fill in all password fields.")
        else:
            try:
                change_password(user["id"], old_password, new_password)
                st.success("Password changed successfully.")
            except AuthError as e:
                st.error(str(e))
