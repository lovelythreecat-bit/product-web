"""Offline signed Alipay fixtures. No credentials, network or persistent database."""

import base64
import json
from datetime import timedelta
from urllib.parse import parse_qsl, urlsplit
from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.audit.models import AuditEvent
from app.auth.models import AuthSession, User
from app.auth.security import digest
from app.config import Settings
from app.ledger.models import CreditAccount, CreditGrant, CreditLedger
from app.ledger.service import now
from app.main import create_app
from app.payments.configuration import gateway_for, save_profile, seal
from app.payments.models import AlipayControl, RechargeOrder
from app.payments.schemas import RechargeTier
from scripts.configure_alipay import parse_profile

BASE = "/api/v1/payments/alipay"
CONTROL = "/api/v1/admin/payments/alipay"
ORIGIN = "https://testserver"
TIER = {"amount_fen": 101, "credits": 23}
APP = "2026000000000001"
SELLER = "2088000000000000"


def sign(key, data):
    raw = key.sign(data.encode(), padding.PKCS1v15(), hashes.SHA256())
    return base64.b64encode(raw).decode()


def fields_text(fields):
    return "&".join(f"{key}={fields[key]}" for key in sorted(fields))


def receipt(key, number, **changes):
    fields = {
        "trade_no": "20261222112233445566",
        "out_trade_no": number,
        "app_id": APP,
        "seller_id": SELLER,
        "notify_type": "trade_status_sync",
        "trade_status": "TRADE_SUCCESS",
        "total_amount": "1.01",
        "subject": "创作积分",
        **changes,
    }
    return {**fields, "sign_type": "RSA2", "sign": sign(key, fields_text(fields))}


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("alipay")
    app = rsa.generate_private_key(65537, 2048)
    provider = rsa.generate_private_key(65537, 2048)
    (folder / "app.pem").write_bytes(
        app.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    (folder / "alipay.pem").write_bytes(
        provider.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return folder, app.public_key(), provider


@pytest.fixture
def shop(keys):
    folder, public, provider = keys
    settings = Settings(
        auth_origins=[ORIGIN],
        text_service_encryption_key=Fernet.generate_key().decode(),
    )
    config = parse_profile(
        {
            "app_id": APP,
            "seller_id": SELLER,
            "origin": ORIGIN,
            "environment": "sandbox",
            "tiers": [TIER],
            "private_key_file": folder / "app.pem",
            "alipay_public_key_file": folder / "alipay.pem",
        }
    )
    app = create_app(settings)
    engine = create_engine(
        "sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False}
    )
    app.state.engine = engine
    for model in (
        User,
        AuthSession,
        CreditAccount,
        CreditGrant,
        CreditLedger,
        RechargeOrder,
        AlipayControl,
        AuditEvent,
    ):
        model.__table__.create(engine)
    with Session(engine) as db:
        db.add(
            AlipayControl(
                environment="sandbox",
                enabled=True,
                app_id=APP,
                seller_id=SELLER,
                config_ciphertext=seal(settings, config),
            )
        )
        db.add(AlipayControl(environment="production"))
        for name in ("first", "second", "admin"):
            user = str(uuid4())
            db.add(
                User(
                    id=user,
                    account_normalized=name,
                    password_hash="-",
                    created_at=now(),
                    role="admin" if name == "admin" else "user",
                )
            )
            db.add(CreditAccount(user_id=user))
            db.add(
                AuthSession(
                    id=str(uuid4()),
                    user_id=user,
                    token_hash=digest(name),
                    csrf_hash=digest("test"),
                    auth_version=0,
                    expires_at=now() + timedelta(hours=1),
                )
            )
        db.commit()
    with TestClient(app, base_url=ORIGIN) as client:
        client.cookies.update({"session": "first", "csrf_token": "test"})
        client.headers.update(
            {"Origin": ORIGIN, "X-Requested-With": "platform", "X-CSRF-Token": "test"}
        )
        yield client, provider, public


def profile(state):
    with Session(state.engine) as db:
        row = db.get(
            AlipayControl, "production" if state.settings.mode == "production" else "sandbox"
        )
        return gateway_for(state.settings, row).config


def replace_fixture(state, config):
    with Session(state.engine) as db, db.begin():
        db.get(AlipayControl, config.environment).config_ciphertext = seal(state.settings, config)


def create(client):
    result = client.post(BASE + "/orders", json={**TIER, "request_key": str(uuid4())})
    assert result.status_code == 200, result.text
    return result.json()["order_no"]


def test_control_admin_only_and_close_preserves_settlement(shop):
    client, provider, _ = shop
    number = create(client)
    close = {"environment": "sandbox", "enabled": False, "expected_version": 0}
    assert client.get(CONTROL).status_code == 403
    assert client.patch(CONTROL, json=close).status_code == 403
    client.cookies.set("session", "admin")
    assert client.get(CONTROL).json()["enabled"]
    assert client.patch(CONTROL, json=close, headers={"X-CSRF-Token": "bad"}).status_code == 403
    assert client.patch(CONTROL, json=close).json() == {
        "environment": "sandbox",
        "enabled": False,
        "version": 1,
        "blocked": None,
    }
    assert client.patch(CONTROL, json={**close, "enabled": True}).status_code == 409
    client.cookies.set("session", "first")
    assert client.get(BASE + "/options").json()["tiers"] == []
    assert (
        client.post(BASE + "/orders", json={**TIER, "request_key": str(uuid4())}).status_code == 403
    )
    for _ in range(2):
        assert client.post(BASE + "/notify", data=receipt(provider, number)).text == "success"
    assert client.post(BASE + f"/orders/{number}/query").json()["status"] == "paid"
    assert client.get("/api/v1/account").json()["available"] == 23
    client.cookies.set("session", "admin")
    reopen = {**close, "enabled": True, "expected_version": 1}
    assert client.patch(CONTROL, json=reopen).json()["enabled"]
    assert client.get(BASE + "/options").json()["tiers"] == [TIER]
    with Session(client.app.state.engine) as db:
        events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at)).all()
        assert [event.action for event in events] == ["alipay_control"] * 2
        assert [event.changes["after"] for event in events] == [False, True]
        assert all(event.actor_id for event in events)


def test_production_control_defaults_off_and_checks_readiness(shop, tmp_path):
    from app.credentials import key_path, prepare_production_payment_key

    client, _, _ = shop
    client.cookies.set("session", "admin")
    state = client.app.state
    config = profile(state)
    enable = {"environment": "production", "enabled": True, "expected_version": 0}
    assert client.patch(CONTROL, json=enable).status_code == 409
    state.settings.mode = "production"
    state.settings.test_only = False
    state.settings.storage_root = tmp_path / "uploads"
    key_path(state.settings).parent.mkdir(mode=0o700)
    prepare_production_payment_key(state.settings, state.engine)
    assert client.get(CONTROL).json()["blocked"] == "unconfigured"
    assert client.patch(CONTROL, json=enable).status_code == 409
    config.environment = "production"
    replace_fixture(state, config)
    assert client.get(CONTROL).json()["blocked"] == "unverified"
    assert client.patch(CONTROL, json=enable).status_code == 409
    config.live_verified = True
    replace_fixture(state, config)
    assert client.get(BASE + "/options").json()["tiers"] == []
    assert client.patch(CONTROL, json=enable).json()["enabled"]
    assert client.get(BASE + "/options").json()["tiers"] == [TIER]
    config.seller_id = "2088000000000001"
    replace_fixture(state, config)
    assert client.get(CONTROL).json()["blocked"] == "merchant_changed"
    assert client.get(BASE + "/options").json()["tiers"] == []
    assert (
        client.patch(CONTROL, json={**enable, "enabled": False, "expected_version": 1}).status_code
        == 200
    )
    config.tiers = []
    replace_fixture(state, config)
    assert client.get(CONTROL).json()["blocked"] == "no_tiers"
    assert client.patch(CONTROL, json={**enable, "expected_version": 2}).status_code == 409


TRIAL = CONTROL + "/trial"
CONFIRM = TRIAL + "/confirm"
CONFIRM_BODY = {"environment": "production", "enabled": False, "expected_version": 0}


@pytest.fixture
def trial_shop(shop, tmp_path):
    from app.credentials import key_path, prepare_production_payment_key

    client, provider, _ = shop
    client.cookies.set("session", "admin")
    assert client.post(TRIAL).status_code == 409
    state = client.app.state
    config = profile(state)
    config.environment = "production"
    config.tiers = "standard"
    state.settings.mode = "production"
    state.settings.test_only = False
    state.settings.storage_root = tmp_path / "uploads"
    key_path(state.settings).parent.mkdir(mode=0o700)
    prepare_production_payment_key(state.settings, state.engine)
    replace_fixture(state, config)
    return client, provider


def test_trial_requires_unverified_closed_standard_production(trial_shop):
    client, _ = trial_shop
    state = client.app.state
    config = profile(state)
    for enabled, verified, tiers in (
        (True, False, "standard"),
        (False, True, "standard"),
        (False, False, [RechargeTier(**TIER)]),
        (False, False, []),
    ):
        config.live_verified = verified
        config.tiers = tiers
        replace_fixture(state, config)
        with Session(state.engine) as db, db.begin():
            db.get(AlipayControl, config.environment).enabled = enabled
        assert "trial_status" not in client.get(CONTROL).json()
        assert client.post(TRIAL).status_code == 409
        assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409


def test_trial_admin_only_fixed_amount_retry_and_separate_confirmation(trial_shop):
    client, provider = trial_shop
    state = client.app.state
    for path, data in ((TRIAL, None), (CONFIRM, CONFIRM_BODY)):
        client.cookies.set("session", "first")
        assert client.post(path, json=data).status_code == 403
        client.cookies.set("session", "admin")
        assert client.post(path, json=data, headers={"X-CSRF-Token": "bad"}).status_code == 403
    assert client.get(CONTROL).json()["trial_status"] == "available"
    assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409
    assert client.get(BASE + "/options").json()["tiers"] == []
    public = {"request_key": str(uuid4()), "amount_fen": 100, "credits": 10}
    assert client.post(BASE + "/orders", json=public).status_code == 403
    trial = client.post(TRIAL).json()
    number = trial["order_no"]
    assert trial["amount_fen"] == 100 and trial["credits"] == 10
    url = urlsplit(trial["checkout_url"])
    assert url.hostname == "openapi.alipay.com"
    assert json.loads(dict(parse_qsl(url.query))["biz_content"])["total_amount"] == "1.00"
    retry = client.post(TRIAL, json={"amount_fen": 2000, "credits": 9000}).json()
    assert retry["order_no"] == number and retry["amount_fen"] == 100 and retry["credits"] == 10
    ctrl = client.get(CONTROL).json()
    assert ctrl["trial_status"] == "pending" and ctrl["trial_order_no"] == number
    assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409
    for _ in range(2):
        data = receipt(provider, number, total_amount="1.00")
        assert client.post(BASE + "/notify", data=data).text == "success"
    assert client.get("/api/v1/account").json()["available"] == 10
    assert client.post(BASE + f"/orders/{number}/query").json()["status"] == "paid"
    assert client.post(TRIAL).json() == {**trial, "status": "paid", "checkout_url": None}
    ctrl = client.get(CONTROL).json()
    assert ctrl["trial_status"] == "paid" and ctrl["blocked"] == "unverified"
    assert not profile(state).live_verified
    for wrong in ({"environment": "sandbox"}, {"enabled": True}, {"expected_version": 1}):
        assert client.post(CONFIRM, json={**CONFIRM_BODY, **wrong}).status_code == 409
    with Session(state.engine) as db, db.begin():
        db.scalar(select(User).where(User.account_normalized == "second")).role = "admin"
    client.cookies.set("session", "second")
    assert client.get(CONTROL).json()["trial_status"] == "available"
    assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409
    client.cookies.set("session", "admin")
    assert client.post(CONFIRM, json=CONFIRM_BODY).json() == {
        "environment": "production", "enabled": False, "blocked": None, "version": 1,
    }
    assert profile(state).live_verified
    assert client.post(TRIAL).status_code == 409
    assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409
    assert client.get(BASE + "/options").json()["tiers"] == []
    with Session(state.engine) as db:
        assert db.scalars(select(RechargeOrder)).one().order_no == number
        assert db.scalars(select(CreditLedger)).one().amount == 10
        events = db.scalars(select(AuditEvent).order_by(AuditEvent.created_at)).all()
        assert [event.action for event in events] == ["alipay_trial", "alipay_trial_confirm"]
        assert events[0].changes["order_no"] == events[1].object_id == number


def test_trial_replaced_only_after_signed_closure(trial_shop):
    client, provider = trial_shop
    trial = client.post(TRIAL).json()
    closed = receipt(provider, trial["order_no"], trade_status="TRADE_CLOSED", total_amount="1.00")
    assert client.post(BASE + "/notify", data=closed).text == "success"
    assert client.get(CONTROL).json()["trial_status"] == "available"
    assert client.post(CONFIRM, json=CONFIRM_BODY).status_code == 409
    next_trial = client.post(TRIAL).json()
    assert next_trial["order_no"] != trial["order_no"]
    assert client.post(TRIAL).json()["order_no"] == next_trial["order_no"]


@pytest.mark.parametrize(
    "tamper", ["missing_ledger", "duplicate_ledger", "wrong_credit", "other_version", "no_audit"]
)
def test_trial_confirmation_requires_current_issuance_and_ledger(trial_shop, tamper):
    client, provider = trial_shop
    state = client.app.state
    number = client.post(TRIAL).json()["order_no"]
    data = receipt(provider, number, total_amount="1.00")
    assert client.post(BASE + "/notify", data=data).text == "success"
    with Session(state.engine) as db, db.begin():
        if tamper == "missing_ledger":
            db.delete(db.scalar(select(CreditLedger)))
        elif tamper == "duplicate_ledger":
            entry = db.scalar(select(CreditLedger))
            db.add(CreditLedger(
                id=str(uuid4()), operation_key="other", grant_id=entry.grant_id,
                kind="alipay", amount=10, user_id=entry.user_id,
                balances_before=entry.balances_before, balances_after=entry.balances_after,
                reason=entry.reason, created_at=now(),
            ))
        elif tamper == "wrong_credit":
            db.scalar(select(CreditGrant)).amount = 11
        elif tamper == "other_version":
            db.get(AlipayControl, "production").version += 1
        else:
            db.delete(db.scalar(select(AuditEvent)))
    body = {**CONFIRM_BODY, "expected_version": int(tamper == "other_version")}
    assert client.post(CONFIRM, json=body).status_code == 409
    assert not profile(state).live_verified


def test_checkout_signing_idempotency_and_ownership(shop):
    client, _, public = shop
    assert client.get(BASE + "/options").json() == {"sandbox": True, "tiers": [TIER]}
    dto = {**TIER, "request_key": str(uuid4())}
    assert (
        client.post(BASE + "/orders", json=dto, headers={"X-CSRF-Token": "bad"}).status_code == 403
    )
    assert client.post(BASE + "/orders", json={**dto, "credits": 30}).status_code == 409
    result = client.post(BASE + "/orders", json=dto).json()
    number = result["order_no"]
    assert client.post(BASE + "/orders", json=dto).json()["order_no"] == number
    url = urlsplit(result["checkout_url"])
    assert url.hostname == "openapi-sandbox.dl.alipaydev.com"
    params = dict(parse_qsl(url.query))
    signature = base64.b64decode(params.pop("sign"))
    public.verify(signature, fields_text(params).encode(), padding.PKCS1v15(), hashes.SHA256())
    assert params["method"] == "alipay.trade.page.pay"
    assert params["notify_url"] == ORIGIN + BASE + "/notify"
    assert json.loads(params["biz_content"])["total_amount"] == "1.01"
    response = client.get(
        BASE + f"/return?out_trade_no={number}&trade_status=TRADE_SUCCESS", follow_redirects=False
    )
    assert response.headers["location"] == "/recharge?order=" + number
    assert client.get("/api/v1/account").json()["available"] == 0
    client.cookies.set("session", "second")
    assert client.post(BASE + f"/orders/{number}/query").status_code == 404


def test_standard_recharge_amounts_and_crediting(shop):
    client, provider, _ = shop
    state = client.app.state
    config = profile(state)
    config = type(config)(**{**config.model_dump(), "tiers": "standard"})
    replace_fixture(state, config)
    catalog = client.get(BASE + "/options").json()
    assert catalog["tiers"] == [
        {"amount_fen": yuan * 100, "credits": yuan * 10} for yuan in (10, 20, 50, 100)
    ]
    assert catalog["custom"] == {"min_yuan": 1, "max_yuan": 1000, "credits_per_yuan": 10}

    def submit(fen, credits):
        return client.post(
            BASE + "/orders",
            json={"amount_fen": fen, "credits": credits, "request_key": str(uuid4())},
        )

    for fen, credits in ((90, 9), (110, 11), (100100, 10010), (1000, 101), (3700, 371)):
        assert submit(fen, credits).status_code == 409
    for yuan in (1, 10, 20, 50, 100, 1000, 37):
        result = submit(yuan * 100, yuan * 10)
        assert result.status_code == 200
        assert result.json()["credits"] == yuan * 10
    number = result.json()["order_no"]
    config.tiers = []
    replace_fixture(state, config)
    assert "custom" not in client.get(BASE + "/options").json()
    assert submit(3700, 370).status_code == 403
    data = receipt(provider, number, total_amount="37.00")
    for _ in range(2):
        assert client.post(BASE + "/notify", data=data).text == "success"
    assert client.get("/api/v1/account").json()["available"] == 370


def test_notify_invalid_duplicate_and_price_change(shop):
    client, provider, _ = shop
    number = create(client)
    other = create(client)
    config = profile(client.app.state)
    config.tiers = []
    replace_fixture(client.app.state, config)
    client.cookies.clear()
    client.headers.clear()

    def send(data):
        return client.post(BASE + "/notify", data=data).text

    valid = receipt(provider, number)
    for changes in (
        {"app_id": "1"},
        {"seller_id": "0"},
        {"total_amount": "0.01"},
        {"out_trade_no": uuid4().hex},
        {"refund_fee": "1.01"},
    ):
        assert send(receipt(provider, number, **changes)) == "failure"
    assert send({**valid, "subject": "modified"}) == "failure"
    assert send({**valid, "sign_type": "RSA"}) == "failure"
    assert send({**valid, "total_amount": ["1.01", "1.01"]}) == "failure"
    assert send(receipt(provider, number, trade_status="WAIT_BUYER_PAY")) == "success"
    with Session(client.app.state.engine) as db:
        assert db.scalar(select(CreditGrant)) is None
    assert send(valid) == send(valid) == "success"
    assert send(receipt(provider, number, trade_status="TRADE_FINISHED")) == "success"
    assert send(receipt(provider, other)) == "failure"
    with Session(client.app.state.engine) as db:
        assert db.get(RechargeOrder, other).status == "pending"
        assert db.scalars(select(CreditLedger)).one().kind == "alipay"
        grant = db.scalars(select(CreditGrant)).one()
        balance = db.get(CreditAccount, grant.user_id)
        assert balance.available == balance.credited_total == 23


@pytest.mark.parametrize("tampered", [False, True])
def test_signed_query_and_delayed_callback(shop, monkeypatch, tampered):
    client, provider, _ = shop
    number = create(client)

    def post(url, *, data, **kwargs):
        assert url == "https://openapi-sandbox.dl.alipaydev.com/gateway.do?charset=utf-8"
        assert "charset" not in data
        assert data["method"] == "alipay.trade.query"
        assert json.loads(data["biz_content"])["out_trade_no"] == number
        raw = json.dumps(
            {
                "code": "10000",
                "out_trade_no": number,
                "trade_status": "TRADE_SUCCESS",
                "total_amount": "1.01",
                "trade_no": "20261222112233445566",
                "x": "a/b",
            }
        )
        raw = raw.replace("/", r"\/")
        signature = sign(provider, raw)
        if tampered:
            raw = raw.replace("a\\/b", "changed")
        envelope = '{"alipay_trade_query_response":' + raw + ',"sign":"' + signature + '"}'
        return httpx.Response(200, text=envelope, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx, "post", post)
    response = client.post(BASE + f"/orders/{number}/query")
    if tampered:
        assert response.status_code == 503
        assert client.get("/api/v1/account").json()["available"] == 0
    else:
        assert response.json()["status"] == "paid"
        assert client.post(BASE + "/notify", data=receipt(provider, number)).text == "success"
        assert client.get("/api/v1/account").json()["available"] == 23


def test_signed_chinese_trade_not_found_keeps_order_pending(shop, monkeypatch):
    client, provider, _ = shop
    number = create(client)

    def post(url, *, data, **kwargs):
        assert urlsplit(url).query == "charset=utf-8"
        assert "charset" not in data
        raw = '{"code":"40004","sub_code":"ACQ.TRADE_NOT_EXIST","sub_msg":"交易不存在"}'
        envelope = (
            '{"alipay_trade_query_response":' + raw + ',"sign":"' + sign(provider, raw) + '"}'
        )
        return httpx.Response(
            200,
            content=envelope.encode(),
            headers={"Content-Type": "text/html;charset=utf-8"},
            request=httpx.Request("POST", url),
        )

    monkeypatch.setattr(httpx, "post", post)
    response = client.post(BASE + f"/orders/{number}/query")
    assert response.json()["status"] == "pending"
    assert client.get("/api/v1/account").json()["available"] == 0


def test_off_and_isolation(shop):
    client, _, _ = shop
    config = profile(client.app.state)
    client.app.state.settings.mode = "production"
    with pytest.raises(ValueError):
        seal(client.app.state.settings, config)
    assert client.get(BASE + "/options").json()["tiers"] == []
    dto = {**TIER, "request_key": str(uuid4())}
    assert client.post(BASE + "/orders", json=dto).status_code == 403
    assert client.post(BASE + "/notify", data={"trade_status": "TRADE_SUCCESS"}).text == "failure"


def test_failed_ledger_write_rolls_back_receipt_and_can_retry(shop, monkeypatch):
    client, provider, _ = shop
    number = create(client)
    valid = receipt(provider, number)

    def fail(*args):
        raise RuntimeError("simulated ledger outage")

    with monkeypatch.context() as patch:
        patch.setattr("app.payments.service.grant_credits", fail)
        assert client.post(BASE + "/notify", data=valid).status_code == 500
    with Session(client.app.state.engine) as db:
        order = db.get(RechargeOrder, number)
        assert order.status == "pending" and order.trade_no is None
        assert db.scalar(select(CreditGrant)) is None
    assert client.post(BASE + "/notify", data=valid).text == "success"
    assert client.get("/api/v1/account").json()["available"] == 23


def test_closed_order_never_credits(shop):
    client, provider, _ = shop
    number = create(client)
    closed = receipt(provider, number, trade_status="TRADE_CLOSED")
    assert client.post(BASE + "/notify", data=closed).text == "success"
    assert client.post(BASE + f"/orders/{number}/query").json()["status"] == "closed"
    assert client.post(BASE + "/notify", data=receipt(provider, number)).text == "failure"
    assert client.get("/api/v1/account").json()["available"] == 0


def test_encrypted_profile_update_is_guarded_and_does_not_open_checkout(shop):
    client, _, _ = shop
    state = client.app.state
    config = profile(state)
    settings = state.settings
    with Session(state.engine) as db:
        row = db.get(AlipayControl, "sandbox")
        assert b"PRIVATE KEY" not in row.config_ciphertext
        assert ORIGIN.encode() not in row.config_ciphertext
        assert "PRIVATE KEY" not in repr(config)
        with pytest.raises(ValueError):
            save_profile(db, settings, config, 0)
        row.enabled = False
        db.commit()
        with pytest.raises(ValueError):
            save_profile(db, settings, config, 1)
        config.tiers = "standard"
        assert save_profile(db, settings, config, 0) == 1
        db.commit()
        assert not row.enabled
        assert profile(state).tiers == "standard"
        event = db.scalar(select(AuditEvent))
        assert event.changes == {"version": 1, "enabled": False}
        config.origin = "https://other.example"
        with pytest.raises(ValueError):
            save_profile(db, settings, config, 1)


def test_pending_order_blocks_replacement_and_invalid_secret_blocks_payment(shop):
    client, _, _ = shop
    state = client.app.state
    config = profile(state)
    create(client)
    with Session(state.engine) as db:
        row = db.get(AlipayControl, "sandbox")
        row.enabled = False
        db.commit()
        with pytest.raises(ValueError, match="pending"):
            save_profile(db, state.settings, config, 0)
        row.enabled = True
        row.config_ciphertext = b"corrupt"
        db.commit()
    assert client.get(BASE + "/options").status_code == 503
    client.cookies.set("session", "admin")
    disable = {"environment": "sandbox", "enabled": False, "expected_version": 0}
    assert client.patch(CONTROL, json=disable).json()["enabled"] is False


def test_offline_upgrade_and_merchant_import(keys, tmp_path, monkeypatch, capsys):
    import io
    import sys
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import text

    from app.admin.models import TextServiceConnection
    from app.agents.media_connection import MediaConnectionRecord
    from scripts import configure_alipay

    folder, _, _ = keys
    engine = create_engine("sqlite://")
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    for model in (AuditEvent, TextServiceConnection, MediaConnectionRecord, User):
        model.__table__.create(engine)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        conn.execute(text("CREATE TABLE generation_parameter_configs (assist_key_ciphertext BLOB)"))
        command.stamp(cfg, "0037_site_brand")
        command.upgrade(cfg, "0041_alipay_credentials")
        command.downgrade(cfg, "0040_video_tier_prices")
        command.upgrade(cfg, "0041_alipay_credentials")
    settings = Settings(storage_root=tmp_path / "storage", auth_origins=[ORIGIN])
    monkeypatch.setattr(configure_alipay, "load_runtime_settings", lambda: settings)
    monkeypatch.setattr(configure_alipay, "create_db_engine", lambda _: engine)
    monkeypatch.setattr(engine, "dispose", lambda: None)
    monkeypatch.setattr(
        sys, "argv", ["configure_alipay", "--mode", "mock", "--expected-version", "0"]
    )
    payload = dict(
        app_id=APP,
        seller_id=SELLER,
        environment="sandbox",
        origin=ORIGIN,
        private_key_file=str(folder / "app.pem"),
        alipay_public_key_file=str(folder / "alipay.pem"),
        tiers="standard",
    )
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    configure_alipay.main()
    with Session(engine) as db:
        row = db.get(AlipayControl, "sandbox")
        assert not row.enabled and row.version == 1
        assert gateway_for(settings, row).config.tiers == "standard"
        assert db.get(AlipayControl, "production").config_ciphertext is None
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        with pytest.raises(RuntimeError, match="Preserve"):
            command.downgrade(cfg, "0040_video_tier_prices")
    payload["seller_id"] = "invalid-secret-value"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    with pytest.raises(SystemExit) as err:
        configure_alipay.main()
    captured = capsys.readouterr()
    for secret in (APP, SELLER, "invalid-secret-value", str(folder)):
        assert secret not in str(err.value) + captured.out + captured.err
