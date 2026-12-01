"""project shows

Revision ID: 7c03d0b796e9
Revises: 0f8f5ca0db07
Create Date: 2026-12-01 17:34:38.612447

"""

from alembic import op
import sqlalchemy as sa


revision = '7c03d0b796e9'
down_revision = '0f8f5ca0db07'
branch_labels = None
depends_on = None


def upgrade() -> None:
    # SQLite 不支持 ALTER COLUMN 与 ADD CONSTRAINT，含改 nullable/FK 的表必须
    # batch 重建；重建时 Alembic 会保留原表的唯一索引（video_id 对 NULL 不冲突）。
    with op.batch_alter_table('shows') as batch_op:
        batch_op.add_column(sa.Column('project_id', sa.Integer(), nullable=True))
        batch_op.alter_column('video_id', existing_type=sa.Integer(), nullable=True)
        batch_op.create_foreign_key(
            'fk_shows_project_id_projects',
            'projects',
            ['project_id'],
            ['id'],
            ondelete='SET NULL',
        )
    op.create_index(op.f('ix_shows_project_id'), 'shows', ['project_id'], unique=False)

    with op.batch_alter_table('tasks') as batch_op:
        batch_op.alter_column('video_id', existing_type=sa.Integer(), nullable=True)


def downgrade() -> None:
    op.drop_index(op.f('ix_shows_project_id'), table_name='shows')
    # 项目报告行的 video_id 为 NULL，回滚为 NOT NULL 前无法恢复单一视频归属；
    # 与常规迁移一致，存在这类数据时 downgrade 会失败，需先人工处理。
    with op.batch_alter_table('shows') as batch_op:
        batch_op.drop_column('project_id')
        batch_op.alter_column('video_id', existing_type=sa.Integer(), nullable=False)

    with op.batch_alter_table('tasks') as batch_op:
        batch_op.alter_column('video_id', existing_type=sa.Integer(), nullable=False)
