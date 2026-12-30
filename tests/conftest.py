import tempfile
from pathlib import Path

import pytest
from werkzeug.security import generate_password_hash

from app import create_app
from config import TestConfig
from database import connect_db, init_schema


@pytest.fixture()
def app_ctx():
    with tempfile.TemporaryDirectory() as tmpdir:
        db_path = str(Path(tmpdir) / "test.db")
        export_dir = str(Path(tmpdir) / "exports")
        upload_dir = str(Path(tmpdir) / "uploads")

        class LocalTestConfig(TestConfig):
            DATABASE_PATH = db_path
            EXPORT_FOLDER = export_dir
            UPLOAD_FOLDER = upload_dir

        app = create_app(LocalTestConfig)

        # Create test admin user
        conn = connect_db(db_path)
        conn.execute(
            """
            INSERT INTO users (username, email, password_hash, full_name, role, is_active)
            VALUES (?, ?, ?, ?, 'admin', 1)
            """,
            ("testadmin", "testadmin@example.com", generate_password_hash("TestPass123!"), "Test Admin"),
        )
        conn.commit()
        conn.close()

        yield app


@pytest.fixture()
def client(app_ctx):
    return app_ctx.test_client()


@pytest.fixture()
def auth_headers(client):
    """Log in and return headers with a valid CSRF token."""
    resp = client.post(
        "/api/auth/login",
        json={"username": "testadmin", "password": "TestPass123!"},
    )
    assert resp.status_code == 200
    token = resp.get_json()["csrf_token"]
    return {"X-CSRF-Token": token}
