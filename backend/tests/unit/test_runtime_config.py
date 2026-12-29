import pytest
from pydantic import ValidationError

from app import config
from app.main import application


def test_api_reads_backend_env_from_any_working_directory(tmp_path, monkeypatch):
    env_file = tmp_path / "backend" / ".env"
    env_file.parent.mkdir()
    env_file.write_text(
        f'APP_STORAGE_ROOT="{tmp_path.as_posix()}"\nAPP_STORAGE_PERSISTENT=true\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", env_file, raising=False)
    monkeypatch.chdir(tmp_path)
    app = application()
    assert app.state.settings.storage_root == tmp_path
    assert app.state.settings.storage_persistent is True


def test_runtime_ignores_shell_overrides_and_expansion(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_EVENT_RETENTION_SECONDS=60\n"
        'APP_AUTH_ORIGINS=["https://${SHELL_HOST}"]\n'
        'APP_GENERATION_POLICY_VERSIONS={"image": "v1"}\n',
        encoding="utf-8-sig",
    )
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", env_file, raising=False)
    monkeypatch.setenv("APP_EVENT_RETENTION_SECONDS", "120")
    monkeypatch.setenv("SHELL_HOST", "other.invalid")
    monkeypatch.setenv("APP_REDIS_URL", "invalid")
    settings = config.load_runtime_settings()
    assert settings.event_retention_seconds == 60
    assert settings.auth_origins == ["https://${SHELL_HOST}"]
    assert settings.generation_policy_versions == {"image": "v1"}
    assert settings.redis_url is None


def test_missing_runtime_file_cannot_load_shell_settings(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", tmp_path / "missing.env", raising=False)
    monkeypatch.setenv("APP_EVENT_RETENTION_SECONDS", "120")
    assert config.load_runtime_settings().event_retention_seconds == 604800


def test_plain_settings_do_not_load_developer_file(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text("APP_EVENT_RETENTION_SECONDS=60\n", encoding="utf-8")
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", env_file, raising=False)
    monkeypatch.setenv("APP_EVENT_RETENTION_SECONDS", "120")
    assert config.Settings().event_retention_seconds == 604800


@pytest.mark.parametrize("field", ["TEXT_MODEL_SERVICE", "TEXT_AGENT_PROFILES", "ALIPAY"])
def test_reject_business_credentials_from_file(tmp_path, monkeypatch, field):
    env_file = tmp_path / ".env"
    env_file.write_text(f"APP_{field}=sensitive-value\n", encoding="utf-8")
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", env_file)
    with pytest.raises(ValueError, match="runtime setting") as exc:
        config.load_runtime_settings()
    assert "sensitive-value" not in str(exc.value)


def test_runtime_file_keeps_production_guards(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "APP_MODE=production\nAPP_TEST_ONLY=true\n", encoding="utf-8"
    )
    monkeypatch.setattr(config, "RUNTIME_ENV_FILE", env_file, raising=False)
    with pytest.raises(ValidationError, match="TEST_ONLY"):
        application()
