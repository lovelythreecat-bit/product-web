"""Only the dedicated opt-in test file can select integration services."""

from pathlib import Path

from dotenv import dotenv_values

TEST_FILE = Path(__file__).resolve().parents[1] / ".env.test"


def service_config(path=TEST_FILE):
    if not path.exists():
        return {}
    values = dotenv_values(path, encoding="utf-8-sig", interpolate=False)
    if (
        values.get("APP_MODE") != "mock"
        or values.get("APP_TEST_ONLY") != "true"
        or values.get("TEST_ONLY") != "true"
    ):
        raise ValueError("Isolated services require explicit mock and TEST_ONLY flags")
    return values
