"""Settings loading tests."""

from config.settings import Settings


def test_default_settings() -> None:
    settings = Settings()
    assert settings.app_name == "MAHA"
    assert settings.environment == "development"
    assert settings.api_v1_prefix == "/api/v1"
    assert "localhost" in settings.database_url


def test_cors_origin_list_splits_and_strips() -> None:
    settings = Settings(cors_origins="http://a.test, http://b.test ")
    assert settings.cors_origin_list == ["http://a.test", "http://b.test"]


def test_cors_origin_list_ignores_empties() -> None:
    settings = Settings(cors_origins="http://a.test,,")
    assert settings.cors_origin_list == ["http://a.test"]


def test_is_production_flag() -> None:
    assert Settings(environment="production").is_production is True
    assert Settings(environment="development").is_production is False


def test_sentry_enabled_flag() -> None:
    assert Settings(sentry_dsn="").sentry_enabled is False
    assert Settings(sentry_dsn="https://x@example.com/1").sentry_enabled is True
