"""按任务保存报告并迁移既有报告的审核记录。"""

import sqlalchemy as sa
from alembic import op

revision = "a739d60a14e1"
down_revision = "1125fbb2e65c"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("tasks") as batch:
        batch.add_column(sa.Column("review_json", sa.JSON(), nullable=True))
        batch.alter_column("stage", existing_type=sa.String(20), type_=sa.String(32))
    with op.batch_alter_table("shows") as batch:
        batch.add_column(sa.Column("task_id", sa.Integer(), nullable=True))
        batch.create_foreign_key("fk_shows_task_id", "tasks", ["task_id"], ["id"], ondelete="SET NULL")
        batch.drop_index("ix_shows_video_id")
        batch.create_index("ix_shows_video_id", ["video_id"])
        batch.create_index("ix_shows_task_id", ["task_id"], unique=True)

    connection = op.get_bind()
    shows = sa.table(
        "shows", sa.column("id", sa.Integer), sa.column("task_id", sa.Integer),
        sa.column("video_id", sa.Integer), sa.column("project_id", sa.Integer),
        sa.column("review_status", sa.String), sa.column("created_at", sa.DateTime),
    )
    tasks = sa.table(
        "tasks", sa.column("id", sa.Integer), sa.column("video_id", sa.Integer),
        sa.column("project_id", sa.Integer), sa.column("status", sa.String),
        sa.column("stage", sa.String), sa.column("progress", sa.Integer),
        sa.column("review_json", sa.JSON(none_as_null=True)),
        sa.column("created_at", sa.DateTime), sa.column("updated_at", sa.DateTime),
    )
    for show in connection.execute(sa.select(shows).order_by(shows.c.id)).all():
        approved = show.review_status == "approved"
        task_id = connection.execute(
            sa.insert(tasks).values(
                video_id=show.video_id,
                project_id=show.project_id,
                stage="done" if approved else "awaiting_report_review",
                status="done" if approved else "waiting",
                progress=100 if approved else 85,
                review_json=None if approved else {"legacy_show_id": show.id},
                created_at=show.created_at,
                updated_at=show.created_at,
            ).returning(tasks.c.id)
        ).scalar_one()
        connection.execute(sa.update(shows).where(shows.c.id == show.id).values(task_id=task_id))


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text(
        "SELECT video_id FROM shows WHERE video_id IS NOT NULL "
        "GROUP BY video_id HAVING COUNT(*) > 1 LIMIT 1"
    )).first() is not None:
        raise RuntimeError("同一视频已有多份报告，无法恢复旧版唯一索引")

    op.execute(
        "UPDATE tasks SET stage = 'failed', status = 'failed' "
        "WHERE stage = 'awaiting_report_review'"
    )
    with op.batch_alter_table("shows") as batch:
        batch.drop_index("ix_shows_task_id")
        batch.drop_constraint("fk_shows_task_id", type_="foreignkey")
        batch.drop_column("task_id")
        batch.drop_index("ix_shows_video_id")
        batch.create_index("ix_shows_video_id", ["video_id"], unique=True)
    with op.batch_alter_table("tasks") as batch:
        batch.drop_column("review_json")
        batch.alter_column("stage", existing_type=sa.String(32), type_=sa.String(20))
