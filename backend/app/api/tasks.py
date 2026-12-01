"""拆解任务接口：创建、列表、重试与取消。

路由只做参数校验与状态转换；真正的执行在 app/tasks/worker.py 的单 Worker
线程里。任务创建成功后 Worker 会被唤醒，前端轮询 /api/tasks 即可。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.project import Project
from app.models.show import Show
from app.models.task import Task
from app.models.video import Video
from app.tasks.snapshot import capture_model_snapshot
from app.tasks.worker import ACTIVE_STATUSES, get_worker

router = APIRouter(tags=["tasks"])

STAGE_LABELS = {
    "preprocessing": "预处理",
    "analyzing": "AI 拆解",
    "rendering": "渲染入库",
    "done": "完成",
    "failed": "失败",
    "canceled": "已取消",
}

_RETRYABLE_STATUSES = ("failed", "canceled")
_CANCELABLE_STATUSES = ("pending", "running")
# 这些状态下任务仍在队列里或正在跑，硬删除会让 Worker 悬空
_ACTIVE_TASK_STATUSES = ("pending", "running", "retrying")
_DELETABLE_TASK_STATUSES = ("failed", "canceled")


def _task_item(task: Task, video_title: str | None, show_id: int | None = None) -> dict:
    return {
        "id": task.id,
        "video_id": task.video_id,
        "video_title": video_title or "",
        "project_id": task.project_id,
        "archived": bool(task.archived),
        # 任务完成入库后的报告 ID，前端据此直达报告详情页
        "show_id": show_id,
        "stage": task.stage,
        # 契约只保证六个 stage；未知值兜底原样返回，避免前端显示空白
        "stage_label": STAGE_LABELS.get(task.stage, task.stage),
        "progress": int(task.progress or 0),
        "error": task.error,
        "created_at": task.created_at,
    }


def _get_task(db: Session, task_id: int) -> Task:
    task = db.get(Task, task_id)
    if task is None:
        raise HTTPException(status_code=404, detail="任务不存在")
    return task


@router.post("/api/videos/{video_id}/analyze-task", status_code=201)
def create_analyze_task(video_id: int, db: Session = Depends(get_db)) -> dict:
    video = db.get(Video, video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="视频不存在")

    active = db.execute(
        select(Task.id)
        .where(Task.video_id == video_id, Task.status.in_(ACTIVE_STATUSES))
        .limit(1)
    ).scalar_one_or_none()
    if active is not None:
        raise HTTPException(status_code=409, detail="该视频已有进行中的拆解任务")

    task = Task(
        video_id=video_id,
        status="pending",
        stage="preprocessing",
        progress=0,
        # 创建时固化配置；执行时即使设置页改了配置也按快照跑
        config_snapshot_json=capture_model_snapshot(db),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    get_worker().wake()
    return {"task_id": task.id}


@router.get("/api/tasks")
def list_tasks(archived: bool = False, db: Session = Depends(get_db)) -> list[dict]:
    # 归档任务是历史记录，默认不混进执行中的任务列表。
    # 项目任务没有单集标题，回落到项目名；报告按 video_id 或 project_id 关联，
    # 两个条件互斥，避免同时命中单集与项目报告造成重复行。
    show_link = or_(
        and_(Task.project_id.is_(None), Show.video_id == Task.video_id),
        and_(Task.project_id.is_not(None), Show.project_id == Task.project_id),
    )
    rows = db.execute(
        select(Task, func.coalesce(Video.title, Project.title), Show.id)
        .join(Video, Video.id == Task.video_id, isouter=True)
        .join(Project, Project.id == Task.project_id, isouter=True)
        .join(Show, show_link, isouter=True)
        .where(Task.archived == archived)
        .order_by(Task.id.desc())
    ).all()
    return [_task_item(task, video_title, show_id) for task, video_title, show_id in rows]


@router.post("/api/tasks/{task_id}/archive")
def archive_task(task_id: int, db: Session = Depends(get_db)) -> dict:
    task = _get_task(db, task_id)
    if task.status != "done":
        raise HTTPException(status_code=409, detail="仅完成的任务可以归档")

    task.archived = True
    db.commit()
    return {"id": task.id, "archived": True}


@router.delete("/api/tasks/{task_id}", status_code=204)
def delete_task(task_id: int, db: Session = Depends(get_db)) -> Response:
    task = _get_task(db, task_id)

    if task.archived or task.status in _DELETABLE_TASK_STATUSES:
        db.delete(task)
        db.commit()
        return Response(status_code=204)
    if task.status in _ACTIVE_TASK_STATUSES:
        raise HTTPException(status_code=409, detail="进行中的任务不能删除")
    # done 且未归档：先归档再删除，避免误删成功任务的历史
    raise HTTPException(status_code=409, detail="完成的任务请先归档")


@router.post("/api/tasks/{task_id}/retry", status_code=201)
def retry_task(task_id: int, db: Session = Depends(get_db)) -> dict:
    _get_task(db, task_id)

    # 用条件更新避免与 Worker 收尾/取消竞态：只有失败/已取消才能重置。
    # 重试是新的执行尝试，重新快照当前配置，用户补配模型后重试才有效。
    result = db.execute(
        update(Task)
        .where(Task.id == task_id, Task.status.in_(_RETRYABLE_STATUSES))
        .values(
            status="pending",
            stage="preprocessing",
            progress=0,
            error=None,
            config_snapshot_json=capture_model_snapshot(db),
            updated_at=func.now(),
        )
    )
    db.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=409, detail="仅失败或已取消的任务可以重试")

    get_worker().wake()
    return {"task_id": task_id}


@router.post("/api/tasks/{task_id}/cancel")
def cancel_task(task_id: int, db: Session = Depends(get_db)) -> dict:
    _get_task(db, task_id)

    # 只标记不杀线程：Worker 在阶段边界看到 canceled 后自然停止。
    result = db.execute(
        update(Task)
        .where(Task.id == task_id, Task.status.in_(_CANCELABLE_STATUSES))
        .values(status="canceled", stage="canceled", updated_at=func.now())
    )
    db.commit()
    if result.rowcount == 0:
        raise HTTPException(status_code=409, detail="仅排队中或运行中的任务可以取消")

    return {
        "task_id": task_id,
        "stage": "canceled",
        "stage_label": STAGE_LABELS["canceled"],
    }
