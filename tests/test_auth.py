"""Tests for core/auth.py — registration, login, validation, and role-based access."""
import pytest
from core.auth import (
    register_user, login_user, AuthError, is_admin, require_admin,
    set_user_role, set_user_active, update_profile, change_password,
    list_all_users,
)


def test_register_creates_user_with_default_role(unique_suffix):
    user = register_user(f"newuser_{unique_suffix}", f"new_{unique_suffix}@test.com", "password123")
    assert user["role"] == "user"
    assert user["username"] == f"newuser_{unique_suffix}"
    assert "password_hash" not in user  # never leak the hash back out


def test_register_duplicate_username_rejected(registered_user, unique_suffix):
    with pytest.raises(AuthError, match="already exists"):
        register_user(registered_user["username"], f"different_{unique_suffix}@test.com", "password123")


def test_register_duplicate_email_rejected(registered_user, unique_suffix):
    with pytest.raises(AuthError, match="already exists"):
        register_user(f"different_{unique_suffix}", registered_user["email"], "password123")


@pytest.mark.parametrize("password", ["short1", "nouppercaseordigits", "12345678"])
def test_register_rejects_weak_passwords(unique_suffix, password):
    with pytest.raises(AuthError):
        register_user(f"weak_{unique_suffix}_{password[:3]}", f"weak_{unique_suffix}_{password[:3]}@test.com", password)


def test_register_rejects_invalid_email(unique_suffix):
    with pytest.raises(AuthError, match="valid email"):
        register_user(f"bademail_{unique_suffix}", "not-an-email", "password123")


def test_login_succeeds_with_correct_credentials(registered_user):
    result = login_user(registered_user["username"], "password123")
    assert result["id"] == registered_user["id"]
    assert result["token"] is not None


def test_login_fails_with_wrong_password(registered_user):
    with pytest.raises(AuthError, match="Invalid"):
        login_user(registered_user["username"], "wrongpassword")


def test_login_works_with_email_too(registered_user):
    result = login_user(registered_user["email"], "password123")
    assert result["id"] == registered_user["id"]


def test_login_is_case_insensitive_for_username(registered_user):
    result = login_user(registered_user["username"].upper(), "password123")
    assert result["id"] == registered_user["id"]


def test_is_admin_distinguishes_roles(registered_user, registered_admin):
    assert is_admin(registered_admin) is True
    assert is_admin(registered_user) is False
    assert is_admin(None) is False


def test_require_admin_blocks_regular_user(registered_user):
    with pytest.raises(AuthError, match="Admin access required"):
        require_admin(registered_user)


def test_require_admin_allows_admin(registered_admin):
    require_admin(registered_admin)  # should not raise


def test_admin_can_change_user_role(registered_admin, registered_user):
    set_user_role(registered_admin, registered_user["id"], "admin")
    users = list_all_users()
    updated = next(u for u in users if u["id"] == registered_user["id"])
    assert updated["role"] == "admin"


def test_non_admin_cannot_change_roles(registered_user, registered_admin):
    with pytest.raises(AuthError):
        set_user_role(registered_user, registered_admin["id"], "user")


def test_admin_can_suspend_user(registered_admin, registered_user):
    set_user_active(registered_admin, registered_user["id"], False)
    with pytest.raises(AuthError, match="Invalid"):
        login_user(registered_user["username"], "password123")
    # Restore so other tests aren't affected if DB is reused
    set_user_active(registered_admin, registered_user["id"], True)


def test_update_profile_changes_name_and_email(registered_user, unique_suffix):
    updated = update_profile(registered_user["id"], full_name="New Name", email=f"changed_{unique_suffix}@test.com")
    assert updated["full_name"] == "New Name"
    assert updated["email"] == f"changed_{unique_suffix}@test.com"


def test_change_password_requires_correct_old_password(registered_user):
    with pytest.raises(AuthError, match="incorrect"):
        change_password(registered_user["id"], "wrongoldpassword", "newpassword123")


def test_change_password_succeeds_and_new_password_works(registered_user):
    change_password(registered_user["id"], "password123", "newpassword456")
    result = login_user(registered_user["username"], "newpassword456")
    assert result["id"] == registered_user["id"]
