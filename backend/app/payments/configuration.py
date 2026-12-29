"""Read the current merchant from the database, including during settlement."""

import json

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException
from sqlalchemy import select

from app.audit.service import audit_admin
from app.payments.alipay import Alipay
from app.payments.models import AlipayControl, RechargeOrder
from app.payments.schemas import AlipayConfig


def environment(settings):
    return "production" if settings.mode == "production" else "sandbox"


def control_row(session, settings, *, write=False, share=False):
    statement = select(AlipayControl).where(AlipayControl.environment == environment(settings))
    if write or share:
        statement = statement.with_for_update(read=share)
    row = session.scalar(statement.execution_options(populate_existing=True))
    if row is None:
        raise HTTPException(503)
    return row


def _cipher(settings):
    key = (
        settings._production_payment_key
        if settings.mode == "production"
        else settings.text_service_encryption_key
    )
    if key is None:
        raise ValueError("Master key required")
    return Fernet(key.get_secret_value().encode("ascii"))


def _validate(settings, config):
    if config.environment != environment(settings) or config.origin not in settings.auth_origins:
        raise ValueError("Check merchant environment and allowed origin")
    return Alipay(config)


def seal(settings, config):
    _validate(settings, config)
    payload = config.model_dump(mode="json")
    payload["private_key"] = config.private_key.get_secret_value()
    payload["alipay_public_key"] = config.alipay_public_key.get_secret_value()
    return _cipher(settings).encrypt(json.dumps({"alipay_v1": payload}).encode())


def gateway_for(settings, row):
    if row.environment != environment(settings):
        raise HTTPException(503)
    if row.config_ciphertext is None:
        return None
    try:
        data = json.loads(_cipher(settings).decrypt(row.config_ciphertext))
        config = AlipayConfig.model_validate(data["alipay_v1"])
        if row.environment != config.environment:
            raise ValueError("Environment mismatch")
        return _validate(settings, config)
    except (InvalidToken, UnsupportedAlgorithm, ValueError, KeyError, TypeError):
        raise HTTPException(503) from None


def save_profile(session, settings, config, expected_version):
    ciphertext = seal(settings, config)
    row = control_row(session, settings, write=True)
    if row.enabled or row.version != expected_version:
        raise ValueError("Close checkout and check the current version first")
    pending = select(RechargeOrder.order_no).where(
        RechargeOrder.environment == row.environment, RechargeOrder.status == "pending"
    )
    if row.config_ciphertext is None:
        # First import must also support settlement of matching pre-migration orders.
        pending = pending.where(
            (RechargeOrder.app_id != config.app_id) | (RechargeOrder.seller_id != config.seller_id)
        )
    if session.scalar(pending.limit(1).with_for_update()) is not None:
        raise ValueError("Reconcile pending orders before changing the merchant")
    row.config_ciphertext = ciphertext
    row.version += 1
    audit_admin(
        session,
        None,
        "alipay_configuration",
        row.environment,
        "更新支付宝商户配置",
        {"version": row.version, "enabled": False},
    )
    return row.version
