"""项目接口：多集视频聚合、集号分配与项目生命周期。

集号约束（1-10、项目内唯一）只在这里校验；单用户桌面场景不额外加数据库唯一索引，
避免与应用层分配逻辑重复维护。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.project import Project
from app.models.task import Task
from app.models.video import Video
from app.tasks.snapshot import capture_model_snapshot
from app.tasks.worker import ACTIVE_STATUSES, get_worker

router = APIRouter(tags=["projects"])

MAX_EPISODES = 10

# Worker 的领取集合不含 waiting（暂停任务不能被重新领取），
# 但「同项目已有进行中任务」的保护必须把等待确认也算进去。
_IN_PROGRESS_TASK_STATUSES = (*ACTIVE_STATUSES, "waiting")


class ProjectCreate(BaseModel):
    # 缺省为空串，由接口统一返回中文 422，避免前端拿到英文校验错误
    title: str = ""


class ProjectUpdate(BaseModel):
    title: str | None = None


class ProjectVideoAdd(BaseModel):
    video_id: int


class AnalyzeTaskRequest(BaseModel):
    auto_review: bool = False


def _get_project(db: Session, project_id: int) -> Project:
    project = db.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="项目不存在")
    return project


def _video_item(video: Video) -> dict:
    return {
        "id": video.id,
        "title": video.title,
        "ep_no": video.ep_no,
        "status": video.status,
        "duration_s": video.duration_s,
        "created_at": video.created_at,
    }


def _project_detail(db: Session, project: Project) -> dict:
    videos = db.execute(
        select(Video)
        .where(Video.project_id == project.id)
        .order_by(Video.ep_no.is_(None), Video.ep_no, Video.id)
    ).scalars().all()
    return {
        "id": project.id,
        "title": project.title,
        "status": project.status,
        # 成功拆解后记录的实际分层模型；历史项目为空，前端按无记录处理
        "analyzed_models": project.analyzed_models,
        "videos": [_video_item(video) for video in videos],
        "created_at": project.created_at,
    }


def _clean_title(raw: str) -> str:
    title = (raw or "").strip()
    if not title:
        raise HTTPException(status_code=422, detail="项目名称不能为空")
    return title


@router.post("/api/projects", status_code=201)
def create_project(payload: ProjectCreate, db: Session = Depends(get_db)) -> dict:
    project = Project(title=_clean_title(payload.title))
    db.add(project)
    db.commit()
    db.refresh(project)
    return {
        "id": project.id,
        "title": project.title,
        "status": project.status,
        "created_at": project.created_at,
    }


@router.get("/api/projects")
def list_projects(db: Session = Depends(get_db)) -> list[dict]:
    rows = db.execute(
        select(Project, func.count(Video.id))
        .outerjoin(Video, Video.project_id == Project.id)
        .group_by(Project.id)
        .order_by(Project.id.desc())
    ).all()
    return [
        {
            "id": project.id,
            "title": project.title,
            "status": project.status,
            "video_count": int(video_count),
            "created_at": project.created_at,
        }
        for project, video_count in rows
    ]


@router.get("/api/projects/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db)) -> dict:
    return _project_detail(db, _get_project(db, project_id))


@router.post("/api/projects/{project_id}/analyze-task", status_code=201)
def create_project_analyze_task(
    project_id: int,
    payload: AnalyzeTaskRequest | None = None,
    db: Session = Depends(get_db),
) -> dict:
    project = _get_project(db, project_id)
    # 旧前端不传 body，保持人工终审；只有显式选择才自动审核放行
    auto_review = payload.auto_review if payload is not None else False

    video_count = (
        db.scalar(
            select(func.count(Video.id)).where(Video.project_id == project.id)
        )
        or 0
    )
    if video_count == 0:
        raise HTTPException(status_code=422, detail="项目还没有集，请先添加视频")

    active = db.execute(
        select(Task.id)
        .where(Task.project_id == project.id, Task.status.in_(_IN_PROGRESS_TASK_STATUSES))
        .limit(1)
    ).scalar_one_or_none()
    if active is not None:
        raise HTTPException(status_code=409, detail="该项目已有进行中的拆解任务")

    task = Task(
        video_id=None,
        project_id=project.id,
        status="pending",
        stage="preprocessing",
        progress=0,
        # 与单集任务一致：创建时固化配置，执行期只读快照
        config_snapshot_json=capture_model_snapshot(db, auto_review=auto_review),
    )
    db.add(task)
    db.commit()
    db.refresh(task)

    get_worker().wake()
    return {"task_id": task.id}


@router.patch("/api/projects/{project_id}")
def update_project(
    project_id: int, payload: ProjectUpdate, db: Session = Depends(get_db)
) -> dict:
    project = _get_project(db, project_id)
    if payload.title is not None:
        project.title = _clean_title(payload.title)
        db.commit()
        db.refresh(project)
    return _project_detail(db, project)


@router.delete("/api/projects/{project_id}", status_code=204)
def delete_project(project_id: int, db: Session = Depends(get_db)) -> Response:
    project = _get_project(db, project_id)
    # 视频保留，只解除归属；集号脱离项目后没有意义，一并清空。
    db.execute(
        update(Video)
        .where(Video.project_id == project.id)
        .values(project_id=None, ep_no=None)
    )
    # 任务历史保留，但项目没了就不能再指向已删除的行。
    db.execute(
        update(Task).where(Task.project_id == project.id).values(project_id=None)
    )
    db.delete(project)
    db.commit()
    return Response(status_code=204)


@router.post("/api/projects/{project_id}/videos")
def add_project_video(
    project_id: int, payload: ProjectVideoAdd, db: Session = Depends(get_db)
) -> dict:
    project = _get_project(db, project_id)
    video = db.get(Video, payload.video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="视频不存在")

    # 重复加入同一项目保持幂等，避免前端重试时把集号顶掉。
    if video.project_id == project.id:
        return _project_detail(db, project)

    # 上限按项目内视频数判断：清空集号但仍留在项目里的视频也占名额
    video_count = db.scalar(
        select(func.count(Video.id)).where(Video.project_id == project.id)
    ) or 0
    if video_count >= MAX_EPISODES:
        raise HTTPException(status_code=422, detail="一个项目最多 10 集")

    used = {
        ep_no
        for ep_no in db.execute(
            select(Video.ep_no).where(
                Video.project_id == project.id, Video.ep_no.is_not(None)
            )
        ).scalars()
        if ep_no is not None
    }

    free = next(
        (number for number in range(1, MAX_EPISODES + 1) if number not in used),
        None,
    )
    if free is None:
        # 集号被重复占用导致计数与集号不一致时，仍然拒绝而不是覆盖别人的集号。
        raise HTTPException(status_code=422, detail="集号已满或冲突")

    # 从其他项目迁入时直接改归属，原项目自动释放该视频的集号。
    video.project_id = project.id
    video.ep_no = free
    db.commit()
    return _project_detail(db, project)
