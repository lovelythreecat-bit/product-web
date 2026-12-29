from datetime import datetime

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    ForeignKey,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.mysql import DATETIME
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class AlipayControl(Base):
    __tablename__ = "alipay_controls"

    environment: Mapped[str] = mapped_column(String(16), primary_key=True)
    config_ciphertext: Mapped[bytes | None] = mapped_column(LargeBinary)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    version: Mapped[int] = mapped_column(BigInteger, default=0)
    app_id: Mapped[str | None] = mapped_column(String(16))
    seller_id: Mapped[str | None] = mapped_column(String(16))


class RechargeOrder(Base):
    __tablename__ = "recharge_orders"
    __table_args__ = (
        UniqueConstraint("user_id", "request_key", name="uq_recharge_request"),
        UniqueConstraint("environment", "trade_no", name="uq_recharge_trade"),
        CheckConstraint("amount_fen > 0 AND credits > 0", name="ck_recharge_amount"),
        CheckConstraint(
            "(status='paid' AND trade_no IS NOT NULL AND credited_at IS NOT NULL) OR "
            "(status IN ('pending','closed') AND trade_no IS NULL AND credited_at IS NULL)",
            name="ck_recharge_status",
        ),
    )
    order_no: Mapped[str] = mapped_column(String(32), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    request_key: Mapped[str] = mapped_column(String(36))
    environment: Mapped[str] = mapped_column(String(16))
    app_id: Mapped[str] = mapped_column(String(16))
    seller_id: Mapped[str] = mapped_column(String(16))
    amount_fen: Mapped[int] = mapped_column(BigInteger)
    credits: Mapped[int] = mapped_column(BigInteger)
    status: Mapped[str] = mapped_column(String(16))
    trade_no: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DATETIME(fsp=6))
    queried_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
    credited_at: Mapped[datetime | None] = mapped_column(DATETIME(fsp=6))
