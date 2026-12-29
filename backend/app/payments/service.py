"""The payer's browser never supplies payment evidence."""

import re
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.ledger.service import grant_credits, locked_account, now
from app.payments.models import RechargeOrder
from app.payments.schemas import STANDARD, RechargeOrderView, RechargeRequest


def view(order, checkout_url=None):
    return RechargeOrderView(
        order_no=order.order_no,
        amount_fen=order.amount_fen,
        credits=order.credits,
        status=order.status,
        checkout_url=checkout_url,
    )


def same_merchant(order, config):
    return (order.environment, order.app_id, order.seller_id) == (
        config.environment,
        config.app_id,
        config.seller_id,
    )


def create_order(session, user_id, gateway, dto: RechargeRequest):
    config = gateway.config
    if config.tiers == "standard":
        yuan, remainder = divmod(dto.amount_fen, 100)
        if remainder or not STANDARD.min_yuan <= yuan <= STANDARD.max_yuan:
            raise HTTPException(409)
        tier = STANDARD.quote(yuan)
    else:
        tier = next((t for t in config.tiers if t.amount_fen == dto.amount_fen), None)
    if tier is None or tier.credits != dto.credits:
        raise HTTPException(409)
    locked_account(session, user_id)
    order = session.scalar(
        select(RechargeOrder)
        .where(RechargeOrder.user_id == user_id, RechargeOrder.request_key == str(dto.request_key))
        .with_for_update()
    )
    if order is None:
        recent = session.scalar(
            select(RechargeOrder.order_no)
            .where(
                RechargeOrder.user_id == user_id,
                RechargeOrder.created_at > now() - timedelta(minutes=1),
            )
            .offset(9)
            .limit(1)
            .with_for_update()
        )
        if recent:
            raise HTTPException(429)
        order = RechargeOrder(
            order_no=uuid4().hex,
            user_id=user_id,
            request_key=str(dto.request_key),
            environment=config.environment,
            app_id=config.app_id,
            seller_id=config.seller_id,
            amount_fen=tier.amount_fen,
            credits=tier.credits,
            status="pending",
            created_at=now(),
        )
        session.add(order)
        session.flush()
    elif (
        not same_merchant(order, config)
        or order.amount_fen != tier.amount_fen
        or order.credits != tier.credits
    ):
        raise HTTPException(409)
    return view(order, gateway.checkout(order) if order.status == "pending" else None)


def owned_order(session, user_id, number):
    order = session.scalar(
        select(RechargeOrder)
        .where(RechargeOrder.order_no == number, RechargeOrder.user_id == user_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    if not order:
        raise HTTPException(404)
    return order


def apply_payment(session, config, evidence):
    """Called only with verified Alipay responses. Lock user -> balance -> order."""
    number = evidence.get("out_trade_no", "")
    trade = evidence.get("trade_no", "")
    amount = evidence.get("total_amount", "")
    status = evidence.get("trade_status")
    if (
        not re.fullmatch(r"[0-9a-f]{32}", number)
        or not re.fullmatch(r"[0-9]{1,64}", trade)
        or not re.fullmatch(r"[0-9]{1,10}(?:\.[0-9]{1,2})?", amount)
        or evidence.get("app_id", config.app_id) != config.app_id
        or evidence.get("seller_id", config.seller_id) != config.seller_id
        or status not in ("TRADE_SUCCESS", "TRADE_FINISHED", "TRADE_CLOSED", "WAIT_BUYER_PAY")
        or evidence.get("gmt_refund")
        or evidence.get("refund_fee")
    ):
        raise ValueError("Invalid payment evidence or refund requires review")
    owner = session.scalar(select(RechargeOrder.user_id).where(RechargeOrder.order_no == number))
    if not owner:
        raise ValueError("Unknown order")
    locked_account(session, owner)
    order = owned_order(session, owner, number)
    if not same_merchant(order, config) or Decimal(amount) * 100 != order.amount_fen:
        raise ValueError("Merchant or amount mismatch")
    if order.status == "paid":
        if order.trade_no != trade or status == "TRADE_CLOSED":
            raise ValueError("Conflicting receipt")
        return order
    if status == "TRADE_CLOSED":
        order.status = "closed"
    elif status in ("TRADE_SUCCESS", "TRADE_FINISHED"):
        if order.status != "pending":
            raise ValueError("Closed order requires review")
        # Claim the unique receipt before any ledger write, in this same transaction.
        order.trade_no, order.credited_at, order.status = trade, now(), "paid"
        session.flush()
        grant_credits(
            session,
            owner,
            "alipay",
            f"alipay:{number}",
            order.credits,
            f"支付宝充值 · {number}",
            None,
        )
    return order
