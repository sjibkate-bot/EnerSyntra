"""Branding: admin sets it once; every signed-in user's printed documents use it."""

import pytest

from .conftest import POSTGRES, login

pytestmark = pytest.mark.skipif(not POSTGRES, reason="PostgreSQL not reachable")
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_branding_is_admin_only_and_printed_for_everyone(client):
    sneha, ananya = login(client, "demo@iniksa.com"), login(client, "sales@iniksa.com")
    assert client.get("/api/settings/branding", headers=ananya).status_code == 403
    head = client.get("/api/branding", headers=ananya).json()
    assert head["name"] == "Iniksa Demo EPC" and head["pan"] == "AAGCI5501N" and head["logo"].startswith("data:image/png;base64,")
    b = client.get("/api/settings/branding", headers=sneha).json()
    keep = {k: b[k] for k in b if k not in ("name", "legal_name", "gstin", "state", "logo")}
    assert client.put("/api/settings/branding", headers=sneha, json={**keep, "colour": "#f5f5f5"}).status_code == 422
    r = client.put("/api/settings/branding", headers=sneha, json={**keep, "bank_account_number": "50200099998888", "colour": "#0b4f8a"})
    assert r.status_code == 200 and r.json()["colour"] == "#0b4f8a"
    hist = client.get("/api/settings/audit", headers=sneha).json()
    entry = next(h for h in hist if h["subject"] == "Branding")
    assert "ending 5678 to ending 8888" in entry["detail"] and "50200099998888" not in entry["detail"]
    client.put("/api/settings/branding", headers=sneha, json=keep)


def test_logo_upload_checks_the_file(client):
    sneha = login(client, "demo@iniksa.com")
    bad = client.post("/api/settings/branding/logo", headers=sneha, files={"file": ("logo.svg", b"<svg/>", "image/svg+xml")})
    assert bad.status_code == 422
    ok = client.post("/api/settings/branding/logo", headers=sneha, files={"file": ("logo.png", PNG, "image/png")})
    assert ok.status_code == 200 and ok.json()["logo"].startswith("data:image/png")
    assert client.delete("/api/settings/branding/logo", headers=sneha).json()["logo"] is None
