"""
Shared pytest fixtures.

IMPORTANT ORDERING NOTE: core/database.py reads DB_PATH from the environment
at *module import time* (a module-level constant), not per-call. So the env
vars below must be set before any `core.*` module is imported anywhere in
the test session. Putting it here, at the top of conftest.py — which pytest
always imports first — guarantees that ordering regardless of test file
collection order.

All tests in the session share one temp SQLite DB. This mirrors how the
real app behaves (one DB file for the whole app) and keeps tests fast by
avoiding a fresh DB per test. To avoid collisions between test functions,
each test creates uniquely-named users/documents (see `unique_suffix`).
"""
import os
import sys
import shutil
import tempfile
import uuid

import pytest

# --- Critical: set env vars BEFORE any core module is imported ---
_TEST_DIR = tempfile.mkdtemp(prefix="contract_analyzer_test_")
os.environ["DB_PATH"] = os.path.join(_TEST_DIR, "test_app.db")
os.environ["UPLOAD_DIR"] = os.path.join(_TEST_DIR, "uploads")
os.environ["REPORTS_DIR"] = os.path.join(_TEST_DIR, "reports")
os.environ["JWT_SECRET"] = "test-secret-do-not-use-in-production"
os.environ.setdefault("GEMINI_API_KEY", "test-placeholder-not-a-real-key")

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.database import init_db  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _init_test_database():
    init_db()
    yield
    shutil.rmtree(_TEST_DIR, ignore_errors=True)


@pytest.fixture
def unique_suffix():
    """A short unique string to avoid username/email collisions across tests sharing one DB."""
    return uuid.uuid4().hex[:8]


@pytest.fixture
def registered_user(unique_suffix):
    from core.auth import register_user
    return register_user(
        username=f"user_{unique_suffix}",
        email=f"user_{unique_suffix}@test.com",
        password="password123",
        full_name="Test User",
    )


@pytest.fixture
def registered_admin(unique_suffix):
    from core.auth import register_user
    return register_user(
        username=f"admin_{unique_suffix}",
        email=f"admin_{unique_suffix}@test.com",
        password="adminpass123",
        full_name="Test Admin",
        role="admin",
    )
