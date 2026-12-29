"""Public checkout and the administrator's separately audited acceptance payment."""

from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select

from app.admin.permissions import authorize_admin
from app.audit.models import AuditEvent
from app.audit.service import audit_admin
from app.auth.routes import DB, PrincipalDep, require_csrf
from app.common.errors import ErrorResponse
from app.ledger.models import CreditGrant, CreditLedger
from app.ledger.service import locked_account
from app.payments.configuration import control_row, gateway_for, seal
from app.payments.models import RechargeOrder
from app.payments.schemas import (
    AlipayControlUpdate,
    AlipayControlView,
    RechargeOrderView,
    RechargeRequest,
)
from app.payments.service import create_order, same_merchant, view

router = APIRouter(
    prefix="/api/v1/admin/payments",
    responses={status: {"model": ErrorResponse} for status in (401, 403, 409, 503)},
)


def describe(control, gateway):
    if control is None:
        raise HTTPException(503)
    config = gateway.config if gateway else None
    blocked = None
    if not config:
        blocked = "unconfigured"
    elif not config.tiers:
        blocked = "no_tiers"
    elif config.environment == "production" and not config.live_verified:
        blocked = "unverified"
    elif control.enabled and (control.app_id, control.seller_id) != (
        config.app_id,
        config.seller_id,
    ):
        blocked = "merchant_changed"
    return AlipayControlView(
        environment=control.environment,
        enabled=control.enabled,
        version=control.version,
        blocked=blocked,
    )


def accepts_orders(row, gateway):
    return row.enabled and describe(row, gateway).blocked is None


def _can_trial(row, gateway):
    return (
        row.environment == "production"
        and not row.enabled
        and gateway is not None
        and gateway.config.environment == "production"
        and not gateway.config.live_verified
        and gateway.config.tiers == "standard"
    )


def _trial_order(session, row, gateway, user_id, *, write=False):
    # Only an administrator's issuance audit for this profile version identifies a trial.
    # A normal one-yuan order, including one from an older profile, cannot qualify.
    event = session.scalar(
        select(AuditEvent)
        .where(
            AuditEvent.actor_id == user_id,
            AuditEvent.action == "alipay_trial",
            AuditEvent.object_id == f"production:{row.version}",
        )
        .order_by(AuditEvent.created_at.desc())
        .limit(1)
    )
    if not event:
        return None
    statement = select(RechargeOrder).where(
        RechargeOrder.order_no == event.changes.get("order_no"),
        RechargeOrder.user_id == user_id,
    )
    if write:
        statement = statement.with_for_update()
    order = session.scalar(statement)
    if (
        not order
        or not same_merchant(order, gateway.config)
        or (order.amount_fen, order.credits) != (100, 10)
    ):
        raise HTTPException(409)
    return None if order.status == "closed" else order


def _admin_view(session, row, gateway, principal):
    result = describe(row, gateway)
    if _can_trial(row, gateway):
        order = _trial_order(session, row, gateway, str(principal.user_id))
        result.trial_status = order.status if order else "available"
        if order:
            result.trial_order_no = order.order_no
    return result


@router.get(
    "/alipay",
    operation_id="admin_get_alipay_control",
    response_model=AlipayControlView,
    response_model_exclude_unset=True,
)
def get_control(request: Request, session: DB, principal: PrincipalDep):
    authorize_admin(session, principal)
    settings = request.app.state.settings
    row = control_row(session, settings)
    return _admin_view(session, row, gateway_for(settings, row), principal)


@router.patch(
    "/alipay",
    operation_id="admin_update_alipay_control",
    response_model=AlipayControlView,
    response_model_exclude_unset=True,
    dependencies=[Depends(require_csrf)],
)
def set_control(dto: AlipayControlUpdate, request: Request, session: DB, principal: PrincipalDep):
    session.rollback()
    authorize_admin(session, principal)
    settings = request.app.state.settings
    row = control_row(session, settings, write=True)
    try:
        gateway = gateway_for(settings, row)
    except HTTPException:
        if dto.enabled:
            raise
        gateway = None  # Even an invalid profile must allow emergency closure.
    before = describe(row, gateway)
    if dto.environment != before.environment or dto.expected_version != before.version:
        raise HTTPException(409)
    if dto.enabled and before.blocked:
        raise HTTPException(409)
    if dto.enabled == before.enabled:
        return _admin_view(session, row, gateway, principal)
    row.enabled = dto.enabled
    row.version += 1
    row.app_id = gateway.config.app_id if dto.enabled else None
    row.seller_id = gateway.config.seller_id if dto.enabled else None
    label = "支付宝沙箱收款" if row.environment == "sandbox" else "支付宝收款"
    audit_admin(
        session,
        principal.user_id,
        "alipay_control",
        label,
        ("开启" if dto.enabled else "关闭") + label,
        {"before": before.enabled, "after": row.enabled, "version": row.version},
    )
    result = _admin_view(session, row, gateway, principal)
    session.commit()
    return result


def _locked_trial(session, settings, principal):
    session.rollback()
    authorize_admin(session, principal)
    row = control_row(session, settings, write=True)
    gateway = gateway_for(settings, row)
    if settings.test_only or not _can_trial(row, gateway):
        raise HTTPException(409)
    user_id = str(principal.user_id)
    locked_account(session, user_id)
    return row, gateway, _trial_order(session, row, gateway, user_id, write=True)


@router.post(
    "/alipay/trial",
    operation_id="admin_create_alipay_trial",
    response_model=RechargeOrderView,
    dependencies=[Depends(require_csrf)],
    responses={429: {"model": ErrorResponse}},
)
def create_trial(request: Request, session: DB, principal: PrincipalDep):
    row, gateway, order = _locked_trial(session, request.app.state.settings, principal)
    if order:
        return view(order, gateway.checkout(order) if order.status == "pending" else None)
    result = create_order(
        session,
        str(principal.user_id),
        gateway,
        RechargeRequest(request_key=uuid4(), amount_fen=100, credits=10),
    )
    audit_admin(
        session, principal.user_id, "alipay_trial", f"production:{row.version}",
        "发起支付宝一元验收", {"order_no": result.order_no},
    )
    session.commit()
    return result


def _check_receipt(session, order):
    if not order or order.status != "paid" or not order.trade_no or not order.credited_at:
        raise HTTPException(409)
    grant = session.scalar(
        select(CreditGrant).where(
            CreditGrant.kind == "alipay", CreditGrant.business_key == f"alipay:{order.order_no}"
        )
    )
    if not grant or grant.user_id != order.user_id or grant.amount != 10 or grant.actor_id:
        raise HTTPException(409)
    entries = session.scalars(
        select(CreditLedger).where(CreditLedger.grant_id == grant.id).limit(2)
    ).all()
    if len(entries) != 1:
        raise HTTPException(409)
    entry = entries[0]
    before, after = entry.balances_before, entry.balances_after
    if (
        entry.operation_key != f"grant:{grant.id}"
        or entry.user_id != order.user_id
        or entry.kind != "alipay"
        or entry.amount != 10
        or not isinstance(before.get("available"), int)
        or after != {**before, "available": before["available"] + 10}
    ):
        raise HTTPException(409)


@router.post(
    "/alipay/trial/confirm",
    operation_id="admin_confirm_alipay_trial",
    response_model=AlipayControlView,
    response_model_exclude_unset=True,
    dependencies=[Depends(require_csrf)],
)
def confirm_trial(dto: AlipayControlUpdate, request: Request, session: DB, principal: PrincipalDep):
    settings = request.app.state.settings
    row, gateway, order = _locked_trial(session, settings, principal)
    if dto.enabled or dto.environment != row.environment or dto.expected_version != row.version:
        raise HTTPException(409)
    _check_receipt(session, order)
    config = gateway.config.model_copy(update={"live_verified": True})
    row.config_ciphertext = seal(settings, config)
    row.version += 1
    audit_admin(
        session, principal.user_id, "alipay_trial_confirm", order.order_no,
        "确认支付宝一元验收到账", {"version": row.version, "enabled": False},
    )
    result = describe(row, gateway_for(settings, row))
    session.commit()
    return result
