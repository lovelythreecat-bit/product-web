"""Store independently configurable video prices alongside the 5s base price."""

import sqlalchemy as sa
from alembic import op

revision = "0040_video_tier_prices"
down_revision = "0039_alipay_controls"
branch_labels = None
depends_on = None

TABLE = "generation_parameter_configs"
FIELDS = ("video_price_10s", "video_price_15s", "video_price_30s")


def upgrade():
    for field in FIELDS:
        op.add_column(TABLE, sa.Column(field, sa.BigInteger(), nullable=True))


def downgrade():
    for field in reversed(FIELDS):
        op.drop_column(TABLE, field)
