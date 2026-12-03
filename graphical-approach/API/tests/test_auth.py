"""Tests for bearer authentication."""


def test_missing_auth_header(client):
    """Requests without Authorization header should get 401."""
    response = client.post("/analyze", json={
        "repository": "owner/repo",
        "github_token": "ghp_test",
    })
    assert response.status_code == 401


def test_invalid_bearer_token(client):
    """Requests with wrong token should get 401."""
    response = client.post(
        "/analyze",
        json={"repository": "owner/repo", "github_token": "ghp_test"},
        headers={"Authorization": "Bearer wrong-token"},
    )
    assert response.status_code == 401
    assert "Invalid" in response.json()["detail"]


def test_valid_bearer_token_passes_auth(client, auth_headers):
    """Valid token should pass auth (may fail later in pipeline, but not on auth)."""
    response = client.post(
        "/analyze",
        json={"repository": "owner/repo", "github_token": "ghp_test"},
        headers=auth_headers,
    )
    # Should not be 401 or 403 — it will be 500 because engine isn't set up,
    # but auth itself should pass.
    assert response.status_code != 401
    assert response.status_code != 403
