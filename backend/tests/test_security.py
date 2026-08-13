"""Security configuration tests."""

from fastapi.testclient import TestClient

from config.security import (
    _SECURITY_HEADERS,
    generate_secret_key,
    validate_production_settings,
)
from config.settings import get_settings


def test_security_headers_present(client: TestClient) -> None:
    response = client.get("/health")
    for header in _SECURITY_HEADERS:
        assert header in response.headers
        assert response.headers[header] == _SECURITY_HEADERS[header]


def test_generate_secret_key_is_strong() -> None:
    key = generate_secret_key()
    assert len(key) >= 32
    assert key != generate_secret_key()


def test_validate_production_settings_detects_default_secret(
    monkeypatch,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    get_settings.cache_clear()
    problems = validate_production_settings()
    assert any("SECRET_KEY" in p for p in problems)


def test_validate_production_settings_detects_wildcard_cors(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("CORS_ORIGINS", "*")
    monkeypatch.setenv("SECRET_KEY", "a-strong-test-secret-value")
    monkeypatch.setenv("DEBUG", "false")
    get_settings.cache_clear()
    problems = validate_production_settings()
    assert any("CORS" in p for p in problems)


def test_validate_production_settings_detects_missing_jwt_secret(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "a-strong-test-secret-value")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "")
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", "https://project.supabase.co/auth/v1")
    get_settings.cache_clear()
    problems = validate_production_settings()
    assert any("SUPABASE_JWT_SECRET" in p for p in problems)


def test_validate_production_settings_detects_missing_jwt_issuer(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "a-strong-test-secret-value")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "a-real-supabase-jwt-secret")
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", "")
    get_settings.cache_clear()
    problems = validate_production_settings()
    assert any("SUPABASE_JWT_ISSUER" in p for p in problems)


def test_validate_production_settings_detects_missing_openai_key(monkeypatch) -> None:
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("SECRET_KEY", "a-strong-test-secret-value")
    monkeypatch.setenv("DEBUG", "false")
    monkeypatch.setenv("SUPABASE_JWT_SECRET", "a-real-supabase-jwt-secret")
    monkeypatch.setenv("SUPABASE_JWT_ISSUER", "https://project.supabase.co/auth/v1")
    monkeypatch.setenv("AI_DEFAULT_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", "")
    get_settings.cache_clear()
    problems = validate_production_settings()
    assert any("OPENAI_API_KEY" in p for p in problems)
