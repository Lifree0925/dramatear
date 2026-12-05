"""project analyzed models

Revision ID: d4c7a9e21b60
Revises: 39dd0dbb1bc3
Create Date: 2026-12-05 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = 'd4c7a9e21b60'
down_revision = '39dd0dbb1bc3'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # 历史项目没有记录；补列后由下一次成功拆解回填。
    op.add_column('projects', sa.Column('analyzed_models', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('projects', 'analyzed_models')
