"""Store the sealed merchant profile beside its versioned control row."""

import sqlalchemy as sa
from alembic import op

revision = "0041_alipay_credentials"
down_revision = "0040_video_tier_prices"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "alipay_controls", sa.Column("config_ciphertext", sa.LargeBinary(), nullable=True)
    )


def downgrade():
    if op.get_bind().scalar(
        sa.text("SELECT COUNT(*) FROM alipay_controls WHERE config_ciphertext IS NOT NULL")
    ):
        raise RuntimeError("Preserve and migrate merchant credentials before downgrading")
    op.drop_column("alipay_controls", "config_ciphertext")
