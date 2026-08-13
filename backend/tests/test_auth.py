"""Authentication endpoint & token-verification tests (D-AUTH / SEC-01..04)."""

from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from app.modules.auth.security import InvalidTokenError, verify_access_token


def test_me_requires_auth(client: TestClient) -> None:
    response = client.get("/api/v1/me")
    assert response.status_code == 401
    assert response.headers.get("www-authenticate") == "Bearer"


def test_me_with_valid_token_returns_identity(
    client: TestClient, auth_header
) -> None:
    headers = auth_header("user-123", email="alice@example.com")
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "alice@example.com"
    assert "id" in body


def test_me_with_expired_token_is_401(
    client: TestClient, auth_header
) -> None:
    headers = auth_header("user-456", exp_offset=timedelta(seconds=-60))
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 401


def test_me_with_garbage_token_is_401(client: TestClient) -> None:
    response = client.get(
        "/api/v1/me", headers={"Authorization": "Bearer not.a.jwt"}
    )
    assert response.status_code == 401


def test_me_with_wrong_audience_is_401(
    client: TestClient, auth_header
) -> None:
    headers = auth_header("user-101", audience="something-else")
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 401


def test_me_with_wrong_issuer_is_401(
    client: TestClient, auth_header
) -> None:
    headers = auth_header("user-102", issuer="https://attacker.example.com/auth/v1")
    response = client.get("/api/v1/me", headers=headers)
    assert response.status_code == 401


def test_me_with_missing_bearer_scheme_is_401(client: TestClient) -> None:
    response = client.get("/api/v1/me", headers={"Authorization": "Token abc"})
    assert response.status_code == 401


def test_verify_access_token_rejects_wrong_secret(
    app_env, mint_token
) -> None:
    token = mint_token("user-999")
    assert isinstance(token, str)
    # Decoding the same token confirms the happy path first.
    assert verify_access_token(token)["sub"] == "user-999"
    with pytest.raises(InvalidTokenError):
        verify_access_token(token + "tampered")


def test_refresh_returns_subject(
    client: TestClient, auth_header
) -> None:
    response = client.post(
        "/api/v1/me/refresh", headers=auth_header("user-111")
    )
    assert response.status_code == 200
    assert response.json()["subject"] == "user-111"
