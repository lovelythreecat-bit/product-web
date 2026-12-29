"""Explicit settings and protected local file configuration."""

import json
from pathlib import Path
from typing import Literal, get_origin
from uuid import UUID

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, PrivateAttr, SecretStr, model_validator

from app.agents.model_configs import TextModelService
from app.agents.text import TextAgentProfile
from app.tasks.schemas import GenerationEstimate

RUNTIME_ENV_FILE = Path(__file__).resolve().parents[1] / ".env"


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)
    # Loaded from a protected file only. Never accepted as an environment setting.
    _production_payment_key: SecretStr | None = PrivateAttr(default=None)

    mode: Literal["mock", "staging", "production"] = "mock"
    test_only: bool = True
    # Production approval authority is unresolved. Only an explicitly isolated
    # mock approver list is supported; there is no production default authority.
    test_only_content_approver_ids: list[UUID] = []
    assist_policy_version: str | None = None
    assist_provider: Literal["deterministic_mock"] | None = None
    assist_timeout_seconds: float = Field(default=60, gt=0, le=60)
    assist_rate_limit: int = Field(default=10, ge=1, le=100)
    auth_origins: list[str] = []
    storage_root: Path | None = None
    storage_persistent: bool = False
    storage_policy_version: str | None = None
    generation_policy_versions: dict[str, str] = {}
    # New tasks: exact agent_id -> estimate, spec_version must equal agent.version.
    # No fallback from historical spec estimates or unreviewed capacity defaults.
    generation_capacity_estimates: dict[str, GenerationEstimate] = {}
    database_url: SecretStr | None = None
    redis_url: SecretStr | None = None
    # Read-only compatibility for legacy task snapshots; new text routing uses the DB.
    text_agent_profiles: dict[str, TextAgentProfile] = {}
    # Legacy callers only. The runtime file cannot supply model service credentials.
    text_model_service: TextModelService | None = None
    text_service_encryption_key: SecretStr | None = Field(default=None, repr=False)
    # Deployment-owned capacity, synchronized with textAgent's per-client limit.
    text_generation_concurrency: int = Field(default=6, ge=1, le=32)
    image_generation_concurrency: int = Field(default=6, ge=1, le=32)
    # videoAgent's singleton worker executes one planning/render job at a time.
    video_generation_concurrency: int = Field(default=1, ge=1, le=32)
    event_retention_seconds: int = Field(default=7 * 86400, ge=1, le=365 * 86400)

    @model_validator(mode="after")
    def reject_test_configuration(self) -> "Settings":
        if self.test_only_content_approver_ids and (self.mode != "mock" or not self.test_only):
            raise ValueError("Content approvers are TEST_ONLY and require mock mode")
        if self.mode != "mock":
            values = [self.database_url, self.redis_url]
            contains_test_value = any(
                value and "TEST_ONLY" in value.get_secret_value().upper() for value in values
            )
            contains_test_value = contains_test_value or (
                self.storage_root is not None and "TEST_ONLY" in str(self.storage_root).upper()
            )
            if self.test_only or contains_test_value:
                raise ValueError("TEST_ONLY configuration is only permitted in mock mode")
        return self


def load_runtime_settings() -> Settings:
    """Read the same literal file for the API, workers and maintenance commands."""
    values = {}
    # Retain the deployed APP_* file format without importing or expanding shell values.
    fields = {
        f"APP_{name.upper()}": name
        for name in Settings.model_fields
        if name not in {"text_agent_profiles", "text_model_service"}
    }
    for key, raw in dotenv_values(
        RUNTIME_ENV_FILE, interpolate=False, encoding="utf-8-sig"
    ).items():
        name = fields.get(key.upper())
        if name is None or name in values or raw is None:
            raise ValueError("Unknown, duplicate or incomplete runtime setting")
        if get_origin(Settings.model_fields[name].annotation) in (list, dict):
            try:
                raw = json.loads(raw)
            except ValueError:
                raise ValueError(f"Invalid JSON for {key}") from None
        values[name] = raw
    return Settings.model_validate(values)
