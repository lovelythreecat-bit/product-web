"""Keep new checkout disabled until explicitly opened by an administrator."""

import sqlalchemy as sa
from alembic import op

revision = "0039_alipay_controls"
down_revision = "0038_recharge_orders"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "alipay_controls",
        sa.Column("environment", sa.String(16), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("version", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("app_id", sa.String(16)),
        sa.Column("seller_id", sa.String(16)),
        mysql_engine="InnoDB",
        mysql_charset="utf8mb4",
        mysql_collate="utf8mb4_bin",
    )
    op.execute("INSERT INTO alipay_controls (environment) VALUES ('sandbox'), ('production')")


def downgrade():
    op.drop_table("alipay_controls")
