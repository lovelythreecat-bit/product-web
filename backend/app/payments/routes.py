import re
from datetime import timedelta
from typing import Annotated

import httpx
from cryptography.exceptions import InvalidSignature
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse, RedirectResponse
from sqlalchemy.exc import IntegrityError

from app.auth.routes import DB, PrincipalDep, require_csrf
from app.common.errors import ErrorResponse
from app.ledger.service import now
from app.payments.configuration import control_row, gateway_for
from app.payments.control import accepts_orders
from app.payments.schemas import (
    PRESETS,
    STANDARD,
    RechargeOptions,
    RechargeOrderView,
    RechargeRequest,
)
from app.payments.service import apply_payment, create_order, owned_order, same_merchant, view

router = APIRouter(
    prefix="/api/v1/payments/alipay",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 404, 409, 429, 503)},
)


@router.get(
    "/options",
    response_model=RechargeOptions,
    response_model_exclude_none=True,
    operation_id="alipay_options",
)
def options(request: Request, session: DB, principal: PrincipalDep):
    settings = request.app.state.settings
    row = control_row(session, settings)
    gateway = gateway_for(settings, row)
    config = gateway.config if gateway else None
    tiers = config.tiers if config and accepts_orders(row, gateway) else []
    custom = None
    if tiers == "standard":
        custom = STANDARD
        tiers = [custom.quote(yuan) for yuan in PRESETS]
    return RechargeOptions(
        sandbox=bool(config and config.environment == "sandbox"),
        tiers=tiers,
        custom=custom,
    )


@router.post(
    "/orders",
    response_model=RechargeOrderView,
    operation_id="alipay_create",
    dependencies=[Depends(require_csrf)],
)
def create(request: Request, session: DB, principal: PrincipalDep, dto: RechargeRequest):
    settings = request.app.state.settings
    # A concurrent close or profile change must wait for the order transaction.
    row = control_row(session, settings, share=True)
    gateway = gateway_for(settings, row)
    if not accepts_orders(row, gateway):
        raise HTTPException(403)
    result = create_order(session, str(principal.user_id), gateway, dto)
    session.commit()
    return result


@router.post(
    "/orders/{number}/query",
    response_model=RechargeOrderView,
    operation_id="alipay_query",
    dependencies=[Depends(require_csrf)],
)
def query(request: Request, session: DB, principal: PrincipalDep, number: str):
    if not re.fullmatch("[0-9a-f]{32}", number):
        raise HTTPException(404)
    user_id = str(principal.user_id)
    settings = request.app.state.settings
    gateway = gateway_for(settings, control_row(session, settings))
    order = owned_order(session, user_id, number)
    if order.status != "pending":
        return view(order)
    if not gateway or not same_merchant(order, gateway.config):
        raise HTTPException(503)
    if order.queried_at and order.queried_at > now() - timedelta(seconds=3):
        return view(order)
    # Release auth and order locks before network I/O; a notification may win the race.
    order.queried_at = now()
    session.commit()
    try:
        evidence = gateway.query(number)
        if not evidence:
            return view(owned_order(session, user_id, number))
        order = apply_payment(session, gateway.config, evidence)
        result = view(order)
        session.commit()
        return result
    except (ValueError, InvalidSignature, httpx.HTTPError, IntegrityError):
        session.rollback()
        raise HTTPException(503) from None


@router.get(
    "/return", response_class=RedirectResponse, status_code=303, operation_id="alipay_return"
)
def browser_return(out_trade_no: str = ""):
    # Forward only an opaque reference. Query parameters cannot change balances.
    suffix = "?order=" + out_trade_no if re.fullmatch("[0-9a-f]{32}", out_trade_no) else ""
    return RedirectResponse("/recharge" + suffix, 303, headers={"Referrer-Policy": "no-referrer"})


async def notification_body(request: Request):
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != (
        "application/x-www-form-urlencoded"
    ):
        return b""
    body = bytearray()
    async for part in request.stream():
        if len(body) + len(part) > 65536:
            return b""
        body.extend(part)
    return bytes(body)


@router.post("/notify", response_class=PlainTextResponse, operation_id="alipay_notify")
def notify(request: Request, session: DB, body: Annotated[bytes, Depends(notification_body)]):
    settings = request.app.state.settings
    gateway = gateway_for(settings, control_row(session, settings))
    if not gateway or not body:
        return "failure"
    try:
        evidence = gateway.notification(body)
        apply_payment(session, gateway.config, evidence)
        session.commit()
    except (ValueError, InvalidSignature, IntegrityError):
        session.rollback()
        return "failure"
    return "success"
