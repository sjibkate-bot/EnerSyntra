"""Shared setup for API tests against a real PostgreSQL database (skipped when none is reachable).

Set ENERSYNTRA_TEST_ADMIN_DATABASE_URL / ENERSYNTRA_TEST_DATABASE_URL to override
the defaults (local server, database ``enersyntra_test``).
"""

from __future__ import annotations

import importlib.util
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import DBAPIError

ADMIN_URL = os.environ.get("ENERSYNTRA_TEST_ADMIN_DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/enersyntra_test")
APP_URL = os.environ.get("ENERSYNTRA_TEST_DATABASE_URL", "postgresql+psycopg://enersyntra_app:enersyntra_app@localhost:5432/enersyntra_test")

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("dbscript", ROOT / "scripts" / "db.py")
dbscript = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(dbscript)


def _postgres_available() -> bool:
    try:
        create_engine(dbscript._server_url(ADMIN_URL)).connect().close()
        return True
    except Exception:
        return False


POSTGRES = _postgres_available()


@pytest.fixture(scope="session")
def client(tmp_path_factory):
    if not POSTGRES:
        pytest.skip("PostgreSQL not reachable")
    from fastapi.testclient import TestClient

    from enersyntra.api.app import app
    from enersyntra.platform import db

    os.environ["ENERSYNTRA_FILES_DIR"] = str(tmp_path_factory.mktemp("files"))
    dbscript.create_database(ADMIN_URL, drop=True)
    dbscript.migrate(ADMIN_URL)
    dbscript.seed(ADMIN_URL, APP_URL)
    dbscript.seed(ADMIN_URL, APP_URL, tenant_name="Other EPC", users=[("other@example.com", "Other Admin", "admin")],
                  with_data=False)
    db.configure(APP_URL)
    with TestClient(app) as c:
        yield c


def login(client, email="demo@iniksa.com", password=dbscript.DEMO_PASSWORD):
    r = client.post("/api/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


