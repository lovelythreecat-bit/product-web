import base64
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from io import BytesIO
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from PIL import Image
from redis import RedisError

from app.auth import captcha, routes
from app.common.errors import register_error_handlers
from app.db import get_session

CODE = "K7U3M"
BODY = {"account": "example", "password": "TEST_ONLY_example"}


class Cache:
    def __init__(self):
        self.values = {}
        self.count = Counter()
        self.fail = False

    def eval(self, script, numkeys, key, *args):
        assert numkeys == 1
        if self.fail:
            raise RedisError("private message")
        if "'INCR'" in script:
            self.count[key] += 1
            return self.count[key]
        if "'SET'" in script:
            value, expires = args
            assert expires == 180 and "'EX'" in script and "'NX'" in script
            self.values[key] = value.encode()
            return b"OK"
        assert "'GETDEL'" in script
        return self.values.pop(key, None)


@pytest.fixture
def client(monkeypatch):
    app = FastAPI()
    app.include_router(routes.router)
    register_error_handlers(app)
    app.state.settings = SimpleNamespace(mode="production", auth_origins=["https://testserver"])
    app.state.auth_rate_prefix = "suite:"
    app.state.auth_redis = Cache()
    app.dependency_overrides[get_session] = lambda: SimpleNamespace(commit=lambda: None)
    monkeypatch.setattr(captcha, "_new_code", lambda: CODE)
    result = SimpleNamespace(
        profile=dict(
            user_id=uuid4(),
            account="example",
            role="user",
            nickname=None,
            bio=None,
            shop_name=None,
            category=None,
            email=None,
            phone=None,
            avatar=None,
            status="active",
            created_at=datetime.now(UTC),
            last_login_at=None,
        ),
        session_token="test",
        csrf_token="test",
        replayed=False,
    )
    monkeypatch.setattr(routes.AuthService, "register_account", lambda *args: result)
    monkeypatch.setattr(routes.AuthService, "authenticate", lambda *args: result)
    with TestClient(app, base_url="https://testserver") as c:
        c.headers.update({"Origin": "https://testserver", "X-Requested-With": "platform"})
        yield c


def issue(client):
    response = client.get("/api/v1/auth/captcha")
    assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
    content = response.json()
    assert set(content) == {"challenge_id", "image", "expires_in"}
    assert content["expires_in"] == 180
    assert content["image"].startswith("data:image/png;base64,")
    png = Image.open(BytesIO(base64.b64decode(content["image"].split(",")[1])))
    assert png.format == "PNG" and png.size == (320, 108)
    assert len(png.getcolors(320 * 108)) > 100
    assert CODE not in str(client.app.state.auth_redis.values)
    return content["challenge_id"]


def invalid(response):
    assert response.status_code == 422
    assert response.headers["x-captcha-error"] == "invalid"
    assert response.json()["error"]["message"] == "验证码错误或已过期，请重新输入。"
    assert CODE not in response.text and "set-cookie" not in response.headers


@pytest.mark.parametrize("mode", ["production", "staging", "mock"])
@pytest.mark.parametrize("action", ["login", "register"])
def test_required_case_insensitive_single_attempt(client, mode, action):
    client.app.state.settings.mode = mode
    path = "/api/v1/auth/" + action
    payload = dict(BODY, request_key="test") if action == "register" else BODY
    invalid(client.post(path, json=payload))
    challenge = issue(client)
    valid = dict(payload, captcha_id=challenge, captcha_code=CODE.lower())
    invalid(client.post(path, json=dict(valid, captcha_code="wrong")))
    invalid(client.post(path, json=valid))
    valid["captcha_id"] = issue(client)
    response = client.post(path, json=valid)
    assert response.status_code == (201 if action == "register" else 200)
    invalid(client.post(path, json=valid))


def test_invalid_code_expires_and_parallel_use(client):
    body = dict(BODY, captcha_id=issue(client), captcha_code=CODE)
    client.app.state.auth_redis.values.clear()
    invalid(client.post("/api/v1/auth/login", json=body))
    body["captcha_id"] = issue(client)

    def submit(_):
        return client.post("/api/v1/auth/login", json=body).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(submit, range(2))) == [200, 422]


def test_captcha_rate_limit_and_redis_failure(client, monkeypatch):
    monkeypatch.setattr(captcha, "ISSUE_LIMIT", 1)
    body = dict(BODY, captcha_id=issue(client), captcha_code=CODE)
    assert client.get("/api/v1/auth/captcha").status_code == 429
    client.app.state.auth_redis.fail = True
    assert client.get("/api/v1/auth/captcha").status_code == 503
    response = client.post("/api/v1/auth/login", json=body)
    assert response.status_code == 503 and "private message" not in response.text
    client.app.state.auth_redis = None
    assert client.get("/api/v1/auth/captcha").status_code == 503
    assert client.post("/api/v1/auth/login", json=body).status_code == 503


def test_unsolved_attempts_never_lock_the_account(client):
    for _ in range(11):
        invalid(client.post("/api/v1/auth/login", json=BODY))
    assert not any("account:" in key for key in client.app.state.auth_redis.count)
    payload = dict(BODY, captcha_id=issue(client), captcha_code=CODE)
    assert client.post("/api/v1/auth/login", json=payload).status_code == 200
