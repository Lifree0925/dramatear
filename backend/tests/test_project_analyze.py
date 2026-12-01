"""批 2 多集编排单测：项目级 L3/L4 聚合、断点续跑、渲染与入库。"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api import projects as projects_api
from app.api import reports as reports_api
from app.api import tasks as tasks_api
from app.core.config import settings
from app.core.database import Base, get_db, make_engine
from app.models.project import Project
from app.models.show import Show
from app.models.task import Task
from app.models.video import Video
from app.pipeline.p2_analyze import analyze as analyze_mod
from app.pipeline.p2_analyze.analyze_project import (
    analyze_project,
    project_cards_dir,
)
from app.pipeline.p2_analyze.provider import ProviderError
from app.pipeline.p2_analyze.schemas import (
    ArcCard,
    Beat,
    BorrowItem,
    DebtItem,
    DebtSugarNet,
    EndingHook,
    EpisodeCard,
    EstablishedAt,
    EvidenceRef,
    HookAnalysis,
    HookSample,
    OnScreenText,
    SceneCard,
    ShowCard,
)
from app.pipeline.p3_render.render import render_project_report
from app.pipeline.p4_library.library import build_show
from app.tasks.snapshot import SnapshotSettingsSession
from app.tasks.worker import TaskWorker


# ---------- 固定 fixture ----------


@pytest.fixture()
def engine(tmp_path: Path):
    eng = make_engine(f"sqlite:///{tmp_path / 'project_analyze.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)


def _evidence(ep: int = 1) -> EvidenceRef:
    return EvidenceRef(ep=ep, t=(0.0, 4.0), frames=[f"ep{ep}_s1_0.jpg"])


def _scene_card() -> SceneCard:
    return SceneCard(
        scene_id="EP1-S1",
        who=["角色A"],
        location="客厅/白天",
        physical_action="角色A站在门边",
        emotion=["紧张"],
        wardrobe_props=[],
        shot_type="中景",
        on_screen_text=OnScreenText(burned_subtitle="", ui_overlay=""),
        review=False,
        evidence=_evidence(),
    )


def _episode_card(ep: int) -> EpisodeCard:
    return EpisodeCard(
        ep=ep,
        beats=[
            Beat(
                seq=1,
                summary=f"EP{ep} 的节拍。",
                scene_refs=[f"EP{ep}-S1"],
                t=(0.0, 4.0),
            )
        ],
        ep_function="定调",
        ending_hook=EndingHook(category="危机", strength=4, evidence=_evidence(ep)),
        debt_sugar_net=DebtSugarNet(
            type="debt",
            content=f"EP{ep} 留下债务",
            public_witness=True,
            evidence=_evidence(ep),
        ),
        reversal_count=0,
        reversal_positions=[],
        conflict=False,
    )


def _arc_card() -> ArcCard:
    return ArcCard(
        debts=[
            DebtItem(
                content="角色A欠角色B一个解释",
                established_at=EstablishedAt(ep=1, t=2.0),
                witnesses=["角色B"],
                escalations=[],
                expected_payoff_episode=2,
            )
        ],
        info_gaps=[],
        villain_escalations=[],
        victory_rhythm=[],
        partial=False,
    )


def _show_card() -> ShowCard:
    return ShowCard(
        engines=[{"engine": "虐恋", "evidence_eps": [1, 2]}],
        hook_analysis=HookAnalysis(
            per_episode=[
                HookSample(ep=1, category="危机", strength=4),
                HookSample(ep=2, category="危机", strength=5),
            ],
            intensity_curve_note="两集悬念强度从 4 升到 5。",
        ),
        hook_distribution={"危机": 2},
        hook_distribution_note="",
        borrow_checklist=[
            BorrowItem(
                q_no=9,
                question="集末钩子怎么留",
                answer="在两集误会最深时切断。",
                evidence=_evidence(1),
            )
        ],
        partial=False,
    )


def _install_fake_llm(
    monkeypatch: pytest.MonkeyPatch,
    calls: list[str],
    *,
    fail_model: type | None = None,
) -> None:
    class FakeLLMClient:
        def __init__(self, cfg) -> None:
            self.layer = getattr(cfg, "layer", "")

        def chat_json(self, messages, model, temperature=0.0):
            calls.append(model.__name__)
            if fail_model is not None and model is fail_model:
                raise ProviderError(f"模拟 {model.__name__} 调用失败")
            if model is SceneCard:
                return _scene_card()
            if model is EpisodeCard:
                match = re.search(r'"ep":\s*(\d+)', messages[1]["content"])
                return _episode_card(int(match.group(1)) if match else 1)
            if model is ArcCard:
                return _arc_card()
            if model is ShowCard:
                return _show_card()
            raise AssertionError(f"未知卡片类型：{model}")

    monkeypatch.setattr(
        analyze_mod, "resolve_layer", lambda _db, layer: SimpleNamespace(layer=layer)
    )
    monkeypatch.setattr(analyze_mod, "LLMClient", FakeLLMClient)


# ---------- 项目/集数据构造 ----------


def _create_project(engine, ep_count: int = 2) -> tuple[int, list[int]]:
    with Session(engine) as db:
        project = Project(title="双集测试剧")
        db.add(project)
        db.flush()
        for ep in range(1, ep_count + 1):
            db.add(
                Video(
                    title=f"第 {ep} 集",
                    status="preprocessed",
                    duration_s=20.0,
                    project_id=project.id,
                    ep_no=ep,
                )
            )
        db.commit()
        video_ids = list(
            db.execute(
                select(Video.id)
                .where(Video.project_id == project.id)
                .order_by(Video.ep_no)
            ).scalars()
        )
        return project.id, video_ids


def _prepare_episode(video_id: int, ep: int) -> None:
    """模拟 P1 实际产物：单集视角固定 EP1，集号由项目编排层覆写。"""

    work_dir = settings.data_dir / "work" / str(video_id)
    frames_dir = work_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    (frames_dir / "ep1_s1_0.jpg").write_bytes(b"fake-jpeg")
    payload = {
        "ep": 1,
        "duration": 20.0,
        "coverage": 0.9,
        "coverage_level": "high",
        "subtitle_sources": ["cc"],
        "asr_pending_review": False,
        "low_subtitle": False,
        "scenes": [
            {
                "id": "EP1-S1",
                "start": 0.0,
                "end": 10.0,
                "subtitle": ["台词一"],
                "asr_text": "",
                "frames": ["ep1_s1_0.jpg"],
            }
        ],
    }
    (work_dir / "episodes.json").write_text(
        json.dumps(payload, ensure_ascii=False), encoding="utf-8"
    )


def _project(engine, project_id: int) -> Project:
    with Session(engine) as db:
        project = db.get(Project, project_id)
        assert project is not None
        return project


# ---------- analyze_project ----------


def test_analyze_project_runs_episodes_and_aggregates(
    engine, monkeypatch
) -> None:
    project_id, video_ids = _create_project(engine)
    for ep, video_id in enumerate(video_ids, start=1):
        _prepare_episode(video_id, ep)
    calls: list[str] = []
    _install_fake_llm(monkeypatch, calls)

    with Session(engine) as db:
        summary = analyze_project(
            db.get(Project, project_id), db, SnapshotSettingsSession({})
        )

    assert summary == {
        "project_id": project_id,
        "ep_count": 2,
        "l1_count": 2,
        "l2_count": 2,
        "l3": True,
        "l4": True,
        "errors": [],
        "warnings": [],
        "partial": False,
    }
    # 逐集 L1/L2 仍落在单集工作目录，与单集链路一致
    for ep, video_id in enumerate(video_ids, start=1):
        cards_dir = settings.data_dir / "work" / str(video_id) / "cards"
        l2 = json.loads((cards_dir / "l2.json").read_text(encoding="utf-8"))
        assert l2["ep"] == ep
        assert (cards_dir / "l1.json").is_file()

    cards_dir = project_cards_dir(project_id)
    l3 = json.loads((cards_dir / "l3.json").read_text(encoding="utf-8"))
    l4 = json.loads((cards_dir / "l4.json").read_text(encoding="utf-8"))
    # 两集样本不再走单集降级，聚合卡必须是 partial=false
    assert l3["partial"] is False
    assert l4["partial"] is False
    assert l4["hook_distribution"]["危机"] == 2
    assert calls.count("EpisodeCard") == 2
    assert calls.count("ArcCard") == 1
    assert calls.count("ShowCard") == 1


def test_analyze_project_resumes_and_skips_completed_episodes(
    engine, monkeypatch
) -> None:
    project_id, video_ids = _create_project(engine)
    for ep, video_id in enumerate(video_ids, start=1):
        _prepare_episode(video_id, ep)
    calls: list[str] = []
    _install_fake_llm(monkeypatch, calls)

    with Session(engine) as db:
        analyze_project(db.get(Project, project_id), db, SnapshotSettingsSession({}))
    first_calls = list(calls)

    # L3/L4 与两集集卡都在盘上：重跑不应再调用任何模型
    with Session(engine) as db:
        summary = analyze_project(
            db.get(Project, project_id), db, SnapshotSettingsSession({})
        )
    assert summary["l2_count"] == 2
    assert summary["l3"] is True
    assert summary["l4"] is True
    assert calls == first_calls

    # 集卡集号与项目集号不一致（如先做过单集拆解）时必须重跑该集
    first_cards = settings.data_dir / "work" / str(video_ids[0]) / "cards"
    stale = json.loads((first_cards / "l2.json").read_text(encoding="utf-8"))
    stale["ep"] = 99
    (first_cards / "l2.json").write_text(
        json.dumps(stale, ensure_ascii=False), encoding="utf-8"
    )
    calls.clear()
    with Session(engine) as db:
        analyze_project(db.get(Project, project_id), db, SnapshotSettingsSession({}))
    assert calls.count("EpisodeCard") == 1
    restored = json.loads((first_cards / "l2.json").read_text(encoding="utf-8"))
    assert restored["ep"] == 1

    # 只删除第二集集卡：续跑只补这一集，第一集不重复计费
    second_cards = settings.data_dir / "work" / str(video_ids[1]) / "cards"
    (second_cards / "l2.json").unlink()
    calls.clear()
    with Session(engine) as db:
        analyze_project(db.get(Project, project_id), db, SnapshotSettingsSession({}))
    assert calls.count("EpisodeCard") == 1
    assert calls.count("ArcCard") == 0
    assert calls.count("ShowCard") == 0


# ---------- Worker 质量门 ----------


def _add_project_task(engine, project_id: int) -> int:
    with Session(engine) as db:
        task = Task(
            video_id=None,
            project_id=project_id,
            status="pending",
            stage="preprocessing",
            progress=0,
            config_snapshot_json={},
        )
        db.add(task)
        db.commit()
        db.refresh(task)
        return task.id


def _read_task(session_factory, task_id: int) -> Task:
    with session_factory() as db:
        task = db.get(Task, task_id)
        assert task is not None
        return task


def test_worker_project_fails_when_l3_fails(engine, session_factory, monkeypatch) -> None:
    project_id, video_ids = _create_project(engine)
    for ep, video_id in enumerate(video_ids, start=1):
        _prepare_episode(video_id, ep)
    task_id = _add_project_task(engine, project_id)
    calls: list[str] = []
    _install_fake_llm(monkeypatch, calls, fail_model=ArcCard)

    TaskWorker(session_factory=session_factory).run_once()

    task = _read_task(session_factory, task_id)
    assert task.status == "failed"
    assert task.stage == "failed"
    assert "L3 层调用失败" in task.error
    assert "模拟 ArcCard 调用失败" in task.error


def test_worker_project_runs_to_done_and_builds_project_show(
    engine, session_factory, monkeypatch
) -> None:
    project_id, video_ids = _create_project(engine)
    for ep, video_id in enumerate(video_ids, start=1):
        _prepare_episode(video_id, ep)
    task_id = _add_project_task(engine, project_id)
    calls: list[str] = []
    _install_fake_llm(monkeypatch, calls)

    assert TaskWorker(session_factory=session_factory).run_once() is True

    task = _read_task(session_factory, task_id)
    assert (task.status, task.stage, task.progress, task.error) == (
        "done",
        "done",
        100,
        None,
    )
    with session_factory() as db:
        show = db.execute(
            select(Show).where(Show.project_id == project_id)
        ).scalar_one()
        assert show.video_id is None
        assert show.title == "双集测试剧"
        assert show.review_status == "pending"
        assert show.partial is False
        assert "### 第 1 集" in show.report_md
        assert "### 第 2 集" in show.report_md
        assert show.report_json["meta"]["total_episodes"] == 2

    # 任务列表：项目任务用 project.title，并关联到项目报告
    client = _client(engine)
    rows = client.get("/api/tasks").json()
    item = next(row for row in rows if row["id"] == task_id)
    assert item["video_id"] is None
    assert item["project_id"] == project_id
    assert item["video_title"] == "双集测试剧"
    assert item["show_id"] == show.id


# ---------- 渲染结构 ----------


def test_render_project_report_contains_every_episode_and_ledgers() -> None:
    l2_cards = [
        _episode_card(1).model_dump(mode="json"),
        _episode_card(2).model_dump(mode="json"),
    ]
    episodes = [
        {
            "video_id": 1,
            "ep": 1,
            "title": "第 1 集",
            "subtitle_sources": ["cc"],
            "asr_pending_review": False,
            "l1_observed": True,
        },
        {
            "video_id": 2,
            "ep": 2,
            "title": "第 2 集",
            "subtitle_sources": ["cc"],
            "asr_pending_review": False,
            "l1_observed": True,
        },
    ]
    report = render_project_report(
        SimpleNamespace(id=1, title="双集测试剧"),
        episodes,
        l2_cards,
        _arc_card().model_dump(mode="json"),
        _show_card().model_dump(mode="json"),
        {"title": "双集测试剧", "total_episodes": 2, "frame_observed": True},
    )

    assert report.startswith("# 《双集测试剧》拆解报告")
    for section in (
        "一页结论",
        "数据卡",
        "逐集节拍表",
        "钩子统计",
        "情绪债账本",
        "信息差账本",
        "追更钩子分析",
        "借鉴清单",
        "质量声明",
    ):
        assert f"## {section}" in report

    # 两个集节拍表都在，且每节内容来自各自 L2 集卡
    assert "### 第 1 集" in report
    assert "### 第 2 集" in report
    assert "| B1 | 0–4s | EP1 的节拍。 | EP1-S1 |" in report
    assert "| B1 | 0–4s | EP2 的节拍。 | EP2-S1 |" in report
    # 数据卡总集数来自项目 meta，不按单集口径写「未公开」
    assert "| 总集数 | 2 |" in report
    # 多集口径：不再出现单集样本声明
    assert "多集样本（partial=false）" in report
    assert "单集样本（partial=true）" not in report
    # L3 债务与 L4 钩子分布均进入报告
    assert "角色A欠角色B一个解释" in report
    assert "| 危机 | 2 |" in report
    assert "两集悬念强度从 4 升到 5。" in report


# ---------- 入库与接口 ----------


def test_build_show_with_project_id_is_idempotent(engine) -> None:
    project_id, _ = _create_project(engine)
    cards = {
        "l2": [
            _episode_card(1).model_dump(mode="json"),
            _episode_card(2).model_dump(mode="json"),
        ],
        "l3": _arc_card().model_dump(mode="json"),
        "l4": _show_card().model_dump(mode="json"),
    }
    with Session(engine) as db:
        project = db.get(Project, project_id)
        show = build_show(project, cards, "revision-1", db, project_id=project_id)
        assert show.video_id is None
        assert show.project_id == project_id
        assert show.title == "双集测试剧"

        rebuilt = build_show(project, cards, "revision-2", db, project_id=project_id)
        assert rebuilt.id == show.id
        assert db.scalar(select(Show).where(Show.project_id == project_id)) is not None
        show_id = show.id

    client = _client(engine)
    pending = client.get("/api/shows", params={"status": "pending"}).json()
    assert len(pending) == 1
    assert pending[0]["id"] == show_id
    assert pending[0]["project_id"] == project_id
    # 单集报告的 project_id 仍为 NULL（回归）
    detail = client.get(f"/api/shows/{show_id}").json()
    assert detail["project_id"] == project_id


def _client(engine) -> TestClient:
    app = FastAPI()
    app.include_router(projects_api.router)
    app.include_router(tasks_api.router)
    app.include_router(reports_api.router)

    def _override_db():
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app)


def test_project_analyze_task_contract_and_conflicts(engine) -> None:
    client = _client(engine)
    assert client.post("/api/projects/999/analyze-task").status_code == 404

    # 空项目必须中文 422，而不是建一个注定失败的任务
    project = client.post("/api/projects", json={"title": "空项目"}).json()
    empty = client.post(f"/api/projects/{project['id']}/analyze-task")
    assert empty.status_code == 422
    assert empty.json()["detail"] == "项目还没有集，请先添加视频"

    project_id, video_ids = _create_project(engine)
    for ep, video_id in enumerate(video_ids, start=1):
        with Session(engine) as db:
            db.get(Video, video_id).status = "preprocessed"
            db.commit()
        _prepare_episode(video_id, ep)

    created = client.post(f"/api/projects/{project_id}/analyze-task")
    assert created.status_code == 201
    assert set(created.json()) == {"task_id"}

    duplicate = client.post(f"/api/projects/{project_id}/analyze-task")
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"] == "该项目已有进行中的拆解任务"
