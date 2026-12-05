"""本批次新 API 单测：项目与集号、任务归档/删除、报告审核流。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api import projects as projects_api
from app.api import reports as reports_api
from app.api import tasks as tasks_api
from app.api import videos as videos_api
from app.core.config import settings
from app.core.database import Base, get_db, make_engine
from app.models.card import Card
from app.models.debt import Debt
from app.models.hook import Hook
from app.models.project import Project
from app.models.show import Show
from app.models.task import Task
from app.models.video import Video


@pytest.fixture()
def engine(tmp_path: Path):
    eng = make_engine(f"sqlite:///{tmp_path / 'batch1.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)


def _client(engine) -> TestClient:
    app = FastAPI()
    app.include_router(projects_api.router)
    app.include_router(tasks_api.router)
    app.include_router(reports_api.router)
    app.include_router(videos_api.router)

    def _override_db():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app)


def _add_video(engine, video_id: int = 1, title: str | None = None) -> None:
    with Session(engine) as db:
        db.add(
            Video(
                id=video_id,
                title=title or f"第 {video_id} 集",
                status="preprocessed",
                duration_s=60.0,
            )
        )
        db.commit()


def _add_task(
    engine,
    *,
    video_id: int = 1,
    status: str = "done",
    archived: bool = False,
    project_id: int | None = None,
) -> int:
    with Session(engine) as db:
        task = Task(
            video_id=video_id,
            status=status,
            stage=status if status in ("done", "failed", "canceled") else "preprocessing",
            progress=0,
            archived=archived,
            project_id=project_id,
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task.id


def _create_project(client: TestClient, title: str = "多集短剧") -> dict:
    response = client.post("/api/projects", json={"title": title})
    assert response.status_code == 201
    return response.json()


# ---------- 项目 CRUD 与集号 ----------


def test_project_crud_contract_and_empty_title(engine) -> None:
    client = _client(engine)

    created = client.post("/api/projects", json={"title": "  多集短剧  "})
    assert created.status_code == 201
    body = created.json()
    assert set(body) == {"id", "title", "status", "created_at"}
    assert body["title"] == "多集短剧"
    assert body["status"] == "draft"

    for payload in ({"title": "   "}, {}):
        invalid = client.post("/api/projects", json=payload)
        assert invalid.status_code == 422
        assert invalid.json()["detail"] == "项目名称不能为空"

    rows = client.get("/api/projects").json()
    assert len(rows) == 1
    assert set(rows[0]) == {"id", "title", "status", "video_count", "created_at"}
    assert rows[0]["video_count"] == 0

    detail = client.get(f"/api/projects/{body['id']}").json()
    assert set(detail) == {
        "id",
        "title",
        "status",
        "analyzed_models",
        "videos",
        "created_at",
    }
    assert detail["analyzed_models"] is None
    assert detail["videos"] == []

    with Session(engine) as db:
        db.get(Project, body["id"]).analyzed_models = {
            "L1": "vision-model",
            "L2": "text-model",
            "L3": "text-model",
            "L4": "text-model",
        }
        db.commit()
    detail = client.get(f"/api/projects/{body['id']}").json()
    assert detail["analyzed_models"] == {
        "L1": "vision-model",
        "L2": "text-model",
        "L3": "text-model",
        "L4": "text-model",
    }

    missing = client.get("/api/projects/9999")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "项目不存在"


def test_project_detail_orders_videos_by_ep_no_nulls_last(engine) -> None:
    _add_video(engine, 1)
    _add_video(engine, 2)
    _add_video(engine, 3)
    client = _client(engine)
    project = _create_project(client)

    assert client.post(
        f"/api/projects/{project['id']}/videos", json={"video_id": 1}
    ).status_code == 200
    assert client.post(
        f"/api/projects/{project['id']}/videos", json={"video_id": 2}
    ).status_code == 200
    # 调整第一集集号，验证详情按 ep_no 升序而非加入顺序
    patched = client.patch("/api/videos/1", json={"ep_no": 5})
    assert patched.status_code == 200
    assert patched.json() == {"id": 1, "project_id": project["id"], "ep_no": 5}

    # 没有集号的视频排在最后
    with Session(engine) as db:
        video = db.get(Video, 3)
        video.project_id = project["id"]
        video.ep_no = None
        db.commit()

    detail = client.get(f"/api/projects/{project['id']}").json()
    assert [video["id"] for video in detail["videos"]] == [2, 1, 3]
    assert [video["ep_no"] for video in detail["videos"]] == [2, 5, None]
    assert set(detail["videos"][0]) == {
        "id",
        "title",
        "ep_no",
        "status",
        "duration_s",
        "created_at",
    }

    updated = client.patch(
        f"/api/projects/{project['id']}", json={"title": "新剧名"}
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "新剧名"
    empty = client.patch(f"/api/projects/{project['id']}", json={"title": ""})
    assert empty.status_code == 422
    assert empty.json()["detail"] == "项目名称不能为空"


def test_add_video_assigns_min_free_ep_and_enforces_limit(engine) -> None:
    for video_id in range(1, 12):
        _add_video(engine, video_id)
    client = _client(engine)
    project = _create_project(client)

    for video_id in (1, 2, 3):
        response = client.post(
            f"/api/projects/{project['id']}/videos", json={"video_id": video_id}
        )
        assert response.status_code == 200
        assert response.json()["videos"][-1]["ep_no"] == video_id

    # 清空集号后，新视频补最小可用集号（项目视频数未满 10）
    assert client.patch("/api/videos/2", json={"ep_no": None}).status_code == 200
    with Session(engine) as db:
        video_2 = db.get(Video, 2)
        assert video_2.project_id == project["id"]
        assert video_2.ep_no is None
    refill = client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 4})
    assert refill.status_code == 200
    ep_by_id = {item["id"]: item["ep_no"] for item in refill.json()["videos"]}
    assert ep_by_id[4] == 2

    for video_id in range(5, 11):
        assert client.post(
            f"/api/projects/{project['id']}/videos", json={"video_id": video_id}
        ).status_code == 200

    # 10 集封顶；重复加入已有视频仍幂等返回，不受上限影响
    full = client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 11})
    assert full.status_code == 422
    assert full.json()["detail"] == "一个项目最多 10 集"
    again = client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 3})
    assert again.status_code == 200
    assert len(again.json()["videos"]) == 10


def test_patch_ep_no_conflict_range_and_detach(engine) -> None:
    _add_video(engine, 1)
    _add_video(engine, 2)
    _add_video(engine, 3)
    client = _client(engine)
    project = _create_project(client)
    client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 1})
    client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 2})

    conflict = client.patch("/api/videos/2", json={"ep_no": 1})
    assert conflict.status_code == 422
    assert conflict.json()["detail"] == "集号已占用"

    out_of_range = client.patch("/api/videos/2", json={"ep_no": 11})
    assert out_of_range.status_code == 422
    assert out_of_range.json()["detail"] == "集号必须在 1-10 之间"

    outsider = client.patch("/api/videos/3", json={"ep_no": 1})
    assert outsider.status_code == 422
    assert outsider.json()["detail"] == "视频未加入项目，无法设置集号"

    assert client.patch("/api/videos/999", json={"ep_no": 1}).status_code == 404

    # 清空集号但保留项目归属；空 body 不改变现状
    cleared = client.patch("/api/videos/2", json={"ep_no": None})
    assert cleared.json() == {"id": 2, "project_id": project["id"], "ep_no": None}
    noop = client.patch("/api/videos/2", json={})
    assert noop.json() == {"id": 2, "project_id": project["id"], "ep_no": None}


def test_delete_project_clears_video_and_task_links(engine) -> None:
    _add_video(engine, 1)
    _add_video(engine, 2)
    client = _client(engine)
    project = _create_project(client)
    client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 1})
    client.post(f"/api/projects/{project['id']}/videos", json={"video_id": 2})
    task_id = _add_task(engine, video_id=1, project_id=project["id"])

    deleted = client.delete(f"/api/projects/{project['id']}")
    assert deleted.status_code == 204
    assert client.get(f"/api/projects/{project['id']}").status_code == 404

    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Project)) == 0
        videos = db.execute(select(Video).order_by(Video.id)).scalars().all()
        assert [(video.project_id, video.ep_no) for video in videos] == [
            (None, None),
            (None, None),
        ]
        assert db.get(Task, task_id).project_id is None


# ---------- 任务归档与删除 ----------


def test_task_archive_and_list_filter(engine) -> None:
    _add_video(engine)
    client = _client(engine)
    done_id = _add_task(engine, status="done")
    failed_id = _add_task(engine, status="failed")
    pending_id = _add_task(engine, status="pending")

    rejected = client.post(f"/api/tasks/{failed_id}/archive")
    assert rejected.status_code == 409
    assert rejected.json()["detail"] == "仅完成的任务可以归档"

    archived = client.post(f"/api/tasks/{done_id}/archive")
    assert archived.status_code == 200
    assert archived.json() == {"id": done_id, "archived": True}

    # 默认列表只含未归档任务
    active = client.get("/api/tasks").json()
    assert {item["id"] for item in active} == {failed_id, pending_id}
    assert all(item["archived"] is False for item in active)
    assert set(active[0]) >= {"id", "project_id", "archived"}

    archived_rows = client.get("/api/tasks", params={"archived": "true"}).json()
    assert [item["id"] for item in archived_rows] == [done_id]
    assert archived_rows[0]["archived"] is True
    assert archived_rows[0]["project_id"] is None


def test_task_delete_conditions(engine) -> None:
    _add_video(engine)
    client = _client(engine)
    pending_id = _add_task(engine, status="pending")
    running_id = _add_task(engine, status="running")
    retrying_id = _add_task(engine, status="retrying")
    done_id = _add_task(engine, status="done")
    failed_id = _add_task(engine, status="failed")
    canceled_id = _add_task(engine, status="canceled")
    archived_id = _add_task(engine, status="done", archived=True)

    for task_id in (pending_id, running_id, retrying_id):
        response = client.delete(f"/api/tasks/{task_id}")
        assert response.status_code == 409
        assert response.json()["detail"] == "进行中的任务不能删除"

    blocked = client.delete(f"/api/tasks/{done_id}")
    assert blocked.status_code == 409
    assert blocked.json()["detail"] == "完成的任务请先归档"

    for task_id in (failed_id, canceled_id, archived_id):
        assert client.delete(f"/api/tasks/{task_id}").status_code == 204

    with Session(engine) as db:
        remaining = set(db.execute(select(Task.id)).scalars())
    assert remaining == {pending_id, running_id, retrying_id, done_id}

    missing = client.delete("/api/tasks/9999")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "任务不存在"


# ---------- 报告审核流 ----------


def _add_show(engine, video_id: int = 1, review_status: str = "pending") -> int:
    with Session(engine) as db:
        show = Show(video_id=video_id, title="待审报告", review_status=review_status)
        db.add(show)
        db.commit()
        db.refresh(show)
        return show.id


def test_legacy_pending_report_requires_task_review(engine) -> None:
    _add_video(engine)
    with Session(engine) as db:
        task = Task(video_id=1, status="waiting", stage="awaiting_report_review")
        db.add(task)
        db.flush()
        show = Show(video_id=1, task_id=task.id, title="待审报告")
        db.add(show)
        db.commit()
        task_id, show_id = task.id, show.id

    client = _client(engine)
    for status in ("pending", "approved", "all"):
        assert client.get("/api/shows", params={"status": status}).json() == []
    invalid = client.get("/api/shows", params={"status": "draft"})
    assert invalid.status_code == 422

    for method, suffix in (("GET", ""), ("POST", "/approve"), ("POST", "/reject")):
        response = client.request(method, f"/api/shows/{show_id}{suffix}")
        assert response.status_code == 409
        assert response.json()["detail"]["task_id"] == task_id
    with Session(engine) as db:
        assert db.get(Show, show_id).review_status == "pending"


def test_approve_show_is_idempotent_and_enters_library(engine) -> None:
    _add_video(engine)
    show_id = _add_show(engine, review_status="approved")
    client = _client(engine)

    approved = client.post(f"/api/shows/{show_id}/approve")
    assert approved.status_code == 200
    assert approved.json() == {"id": show_id, "review_status": "approved"}

    again = client.post(f"/api/shows/{show_id}/approve")
    assert again.status_code == 200
    assert again.json() == {"id": show_id, "review_status": "approved"}

    rows = client.get("/api/shows").json()
    assert [row["id"] for row in rows] == [show_id]
    assert rows[0]["review_status"] == "approved"
    assert client.get("/api/shows", params={"status": "pending"}).json() == []

    assert client.post("/api/shows/9999/approve").status_code == 404


def test_reject_show_deletes_children_and_keeps_work_files(engine, tmp_path) -> None:
    _add_video(engine)
    show_id = _add_show(engine, review_status="approved")
    with Session(engine) as db:
        db.add(Card(show_id=show_id, layer="L2", card_index=0, data_json={"a": 1}))
        db.add(Hook(show_id=show_id, ep=1, category="反转", strength=4))
        db.add(
            Debt(
                show_id=show_id,
                content="一笔债",
                established_at="EP1 @ 1s",
                witnesses_json=[],
            )
        )
        db.commit()

    work_file = tmp_path / "work" / "1" / "report.md"
    work_file.parent.mkdir(parents=True)
    work_file.write_text("报告产物", encoding="utf-8")

    client = _client(engine)
    rejected = client.post(f"/api/shows/{show_id}/reject")
    assert rejected.status_code == 204

    with Session(engine) as db:
        assert db.get(Show, show_id) is None
        assert db.scalar(select(func.count()).select_from(Card)) == 0
        assert db.scalar(select(func.count()).select_from(Hook)) == 0
        assert db.scalar(select(func.count()).select_from(Debt)) == 0
    # 产物目录保留，允许用户重新拆解
    assert work_file.is_file()

    assert client.get(f"/api/shows/{show_id}").status_code == 404
    assert client.post("/api/shows/9999/reject").status_code == 404
