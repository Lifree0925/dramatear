"""禁止复用已完成审核的任务 ID。"""

import sqlalchemy as sa
from alembic import op

revision = "c240c4a393df"
down_revision = "a739d60a14e1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("tasks", recreate="always", table_kwargs={"sqlite_autoincrement": True}):
        pass


    connection = op.get_bind()
    tasks = sa.table(
        "tasks", sa.column("id", sa.Integer), sa.column("status", sa.String),
        sa.column("review_json", sa.JSON),
    )
    shows = sa.table(
        "shows", sa.column("id", sa.Integer), sa.column("task_id", sa.Integer),
        sa.column("review_status", sa.String), sa.column("report_json", sa.JSON),
    )
    rows = connection.execute(
        sa.select(shows.c.id, shows.c.report_json, tasks.c.id, tasks.c.review_json)
        .join_from(shows, tasks, shows.c.task_id == tasks.c.id)
        .where(shows.c.review_status == "approved", tasks.c.status == "done")
    ).all()
    for show_id, report, task_id, review in rows:
        report = {**(report or {}), "review_task_id": task_id}
        if isinstance(review, dict) and "items" in review:
            report["review_evidence"] = {
                "media": review.get("media", {}),
                "items": {
                    item["id"]: {"video_id": item.get("video_id"), "frames": item.get("frames", [])}
                    for item in review["items"]
                },
            }
        connection.execute(
            sa.update(shows).where(shows.c.id == show_id).values(task_id=None, report_json=report)
        )
        connection.execute(sa.delete(tasks).where(tasks.c.id == task_id))


def downgrade() -> None:
    with op.batch_alter_table("tasks", recreate="always"):
        pass
