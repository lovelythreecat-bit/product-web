"""Alipay order snapshots, including unique requests and channel receipts."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.mysql import DATETIME

revision = "0038_recharge_orders"
down_revision = "0037_site_brand"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "recharge_orders",
        sa.Column("order_no", sa.String(32), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("request_key", sa.String(36), nullable=False),
        sa.Column("environment", sa.String(16), nullable=False),
        sa.Column("app_id", sa.String(16), nullable=False),
        sa.Column("seller_id", sa.String(16), nullable=False),
        sa.Column("amount_fen", sa.BigInteger(), nullable=False),
        sa.Column("credits", sa.BigInteger(), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("trade_no", sa.String(64)),
        sa.Column("created_at", DATETIME(fsp=6), nullable=False),
        sa.Column("queried_at", DATETIME(fsp=6)),
        sa.Column("credited_at", DATETIME(fsp=6)),
        sa.UniqueConstraint("user_id", "request_key", name="uq_recharge_request"),
        sa.UniqueConstraint("environment", "trade_no", name="uq_recharge_trade"),
        sa.CheckConstraint("amount_fen > 0 AND credits > 0", name="ck_recharge_amount"),
        sa.CheckConstraint(
            "(status='paid' AND trade_no IS NOT NULL AND credited_at IS NOT NULL) OR "
            "(status IN ('pending','closed') AND trade_no IS NULL AND credited_at IS NULL)",
            name="ck_recharge_status",
        ),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )


def downgrade():
    op.drop_table("recharge_orders")
