"""初始 settings 表

Revision ID: 0001_initial_settings
Revises:
Create Date: 2026-12-01

"""

import sqlalchemy as sa
from alembic import op

revision = "0001_initial_settings"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "settings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("default_base_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("default_api_key", sa.Text(), server_default="", nullable=False),
        sa.Column(
            "default_model_name",
            sa.String(length=200),
            server_default="GLM-5.3-Flash",
            nullable=False,
        ),
        sa.Column("asr_base_url", sa.String(length=500), server_default="", nullable=False),
        sa.Column("asr_api_key", sa.Text(), server_default="", nullable=False),
        sa.Column("asr_model_name", sa.String(length=200), server_default="", nullable=False),
        sa.Column("layer_overrides", sa.JSON(), server_default="{}", nullable=False),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("CURRENT_TIMESTAMP"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade() -> None:
    op.drop_table("settings")
