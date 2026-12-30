"""Signing failures never expose a private key or silently rotate identity."""

import os

import pytest
from fastapi.testclient import TestClient

from agentshield import webapp
from agentshield.judge_audit import keypair, verify


@pytest.fixture
def signing_client(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    webapp.signing.cache_clear()
    path = tmp_path / ".agentshield" / "judge" / "signing.key"
    try:
        with TestClient(
            webapp.app, client=("127.0.0.1", 5000), headers={"X-AgentShield": "local"}
        ) as client:
            yield client, path
    finally:
        webapp.signing.cache_clear()


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_signed_endpoints_fail_closed_for_insecure_key(signing_client):
    client, path = signing_client
    original = keypair(path).private_bytes_raw()
    path.chmod(0o644)
    response = client.get("/api/key")
    assert response.status_code == 503
    assert "Restore the original key" in response.json()["detail"]
    assert str(path) not in response.text
    response = client.post("/api/run", json={"case": "en-visible-1", "injected": True})
    assert response.status_code == 503
    assert "signature" not in response.json()
    path.chmod(0o600)
    assert path.read_bytes() == original
    public = client.get("/api/key")
    signed = client.post("/api/run", json={"case": "en-visible-1", "injected": False})
    assert public.status_code == signed.status_code == 200
    assert verify(signed.json(), public.content)["case"] == "en-visible-1"


def test_signer_does_not_rotate_after_storage_loss_or_replacement(signing_client):
    client, path = signing_client
    public = client.get("/api/key")
    assert public.status_code == 200
    original = path.read_bytes()
    path.unlink()
    assert client.get("/api/key").status_code == 503
    assert not path.exists()
    other = keypair(path).private_bytes_raw()
    assert other != original
    assert client.get("/api/key").status_code == 503
    assert path.read_bytes() == other
    path.write_bytes(original)
    restored = client.get("/api/key")
    assert restored.status_code == 200 and restored.content == public.content


@pytest.mark.skipif(os.name != "posix", reason="POSIX permissions")
def test_cached_signer_rechecks_permissions_before_every_signature(signing_client):
    client, path = signing_client
    public = client.get("/api/key")
    assert public.status_code == 200
    path.chmod(0o644)
    assert client.get("/api/key").status_code == 503
    assert (
        client.post("/api/run", json={"case": "en-visible-1", "injected": True}).status_code == 503
    )
    path.chmod(0o400)
    assert client.get("/api/key").content == public.content
