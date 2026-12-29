"""TEST_ONLY harness safety must fail closed before any database or process opens."""

import importlib.util

import pytest


def harness():
    spec = importlib.util.find_spec("tests.browser_support.runtime")
    assert spec is not None, "Missing fail-closed browser runtime"
    from tests.browser_support.runtime import validate_environment

    return validate_environment


@pytest.mark.parametrize("mode,flag", [("production", "true"), ("mock", "false"), ("mock", "")])
def test_harness_rejects_non_test_mode(tmp_path, mode, flag):
    path = tmp_path / "services"
    path.write_text(f"APP_MODE={mode}\nAPP_TEST_ONLY={flag}\nTEST_ONLY=true\n")
    with pytest.raises(ValueError, match="explicit mock"):
        harness()(path)


def test_harness_rejects_non_test_database(tmp_path):
    path = tmp_path / "services"
    path.write_text(
        "APP_MODE=mock\nAPP_TEST_ONLY=true\nTEST_ONLY=true\n"
        "TEST_DATABASE_URL=mysql+pymysql://ecommerce_test@localhost/production\n"
    )
    with pytest.raises(ValueError, match="local ecommerce_test"):
        harness()(path)


def test_harness_accepts_only_local_isolated_services(tmp_path):
    path = tmp_path / "services"
    db = "mysql+pymysql://ecommerce_test@127.0.0.1/ecommerce_ai_test"
    redis = "redis://127.0.0.1:16379/15"
    path.write_text(
        "APP_MODE=mock\nAPP_TEST_ONLY=true\nTEST_ONLY=true\n"
        f"TEST_DATABASE_URL={db}\nTEST_REDIS_URL={redis}\n"
    )
    assert harness()(path) == (db, redis)
