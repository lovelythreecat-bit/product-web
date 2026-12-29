"""Concurrent receipt delivery against the migrated, isolated MySQL test schema."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.ledger.models import CreditAccount, CreditGrant, CreditLedger
from app.ledger.service import now
from app.payments.configuration import control_row
from app.payments.control import accepts_orders
from app.payments.models import RechargeOrder
from app.payments.schemas import RechargeRequest, RechargeTier
from app.payments.service import apply_payment, create_order
from app.tasks import models as task_models  # noqa: F401 - credit ledger task foreign key


@pytest.mark.integration
def test_merchant_switch_is_seeded_closed_and_isolated(db_session):
    sandbox = SimpleNamespace(
        config=SimpleNamespace(
            environment="sandbox",
            app_id="2026000000000001",
            seller_id="2088000000000000",
            tiers="standard",
        )
    )
    production = SimpleNamespace(
        config=SimpleNamespace(
            environment="production",
            app_id="2026000000000001",
            seller_id="2088000000000000",
            tiers="standard",
            live_verified=True,
        )
    )
    mock = SimpleNamespace(mode="mock")
    row = control_row(db_session, mock, write=True)
    live = control_row(db_session, SimpleNamespace(mode="production"), share=True)
    assert not row.enabled and not accepts_orders(live, production)
    row.enabled = True
    row.app_id, row.seller_id = sandbox.config.app_id, sandbox.config.seller_id
    db_session.flush()
    assert accepts_orders(control_row(db_session, mock, share=True), sandbox)
    assert not accepts_orders(live, production)


@pytest.mark.integration
def test_parallel_payment_receipts_credit_once(mysql_engine):
    owner = str(uuid4())
    tier = RechargeTier(amount_fen=101, credits=23)
    config = SimpleNamespace(
        environment="sandbox",
        app_id="2026000000000001",
        seller_id="2088000000000000",
        tiers=[tier],
    )
    gateway = SimpleNamespace(config=config, checkout=lambda _: None)
    dto = RechargeRequest(request_key=uuid4(), **tier.model_dump())
    with Session(mysql_engine) as db, db.begin():
        db.add(
            User(
                id=owner,
                account_normalized="test_" + owner,
                password_hash="TEST_ONLY",
                created_at=now(),
            )
        )
        db.flush()
        db.add(CreditAccount(user_id=owner))
        db.flush()
        number = create_order(db, owner, gateway, dto).order_no

    evidence = {
        "out_trade_no": number,
        "trade_no": str(uuid4().int),
        "total_amount": "1.01",
        "trade_status": "TRADE_SUCCESS",
    }
    gate = Barrier(4)

    def deliver(_):
        with Session(mysql_engine) as db, db.begin():
            gate.wait(timeout=10)
            return apply_payment(db, config, evidence).status

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(deliver, range(4))) == ["paid"] * 4
    with Session(mysql_engine) as db:
        assert db.get(RechargeOrder, number).status == "paid"
        assert db.get(CreditAccount, owner).available == 23
        grant = db.scalars(select(CreditGrant).where(CreditGrant.user_id == owner)).one()
        entry = db.scalars(select(CreditLedger).where(CreditLedger.user_id == owner)).one()
        assert grant.id == entry.grant_id
        assert grant.amount == entry.amount == 23
