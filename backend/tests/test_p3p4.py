"""S5a P3/P4 单测：报告渲染、爆款库入库与检索。"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api import reports as reports_api
from app.core.config import settings
from app.core.database import Base, get_db, make_engine
from app.models.card import Card
from app.models.debt import Debt
from app.models.hook import Hook
from app.models.show import Show
from app.models.template import Template
from app.models.video import Video
from app.pipeline.p3_render.render import render_report
from app.pipeline.p4_library.library import build_show


# ---------- 构造卡片与视频 ----------


def _evidence(
    ep: int = 1,
    t: tuple[float, float] = (0.0, 4.0),
    frames: list[str] | None = None,
) -> dict:
    return {
        "ep": ep,
        "t": [t[0], t[1]],
        "frames": ["ep1_s1_0.jpg"] if frames is None else frames,
    }


def _video(video_id: int = 1, title: str = "冰球队长与书呆子女孩") -> SimpleNamespace:
    return SimpleNamespace(
        id=video_id,
        title=title,
        meta_json={"author": "@afterdarkdramas"},
        duration_s=54.753,
    )


def _meta() -> dict:
    return {
        "title": "冰球队长与书呆子女孩",
        "author": "@afterdarkdramas",
        "duration_s": 54.753,
        "subtitle_sources": ["asr"],
        "asr_pending_review": True,
        "coverage_level": "high",
        "ep": 1,
    }


def _cards(*, invalid_entries: bool = False, with_l1: bool = True) -> dict:
    beats = [
        {
            "seq": 1,
            "summary": "角色A把真相说了一半。",
            "scene_refs": ["EP1-S1"],
            "t": [0.0, 4.0],
        },
        {
            "seq": 2,
            "summary": "角色B误会后摔门离开。",
            "scene_refs": ["EP1-S2"],
            "t": [4.0, 8.0],
        },
    ]
    if invalid_entries:
        beats.append(
            {
                "seq": 3,
                "summary": "无时间引用的编造结论。",
                "scene_refs": [],
                "t": [8.0, 2.0],
            }
        )

    debts = [
        {
            "content": "角色B误以为角色A背叛",
            "established_at": {"ep": 1, "t": 6.0},
            "witnesses": ["角色C"],
            "escalations": [{"content": "证据被角色C看见", "ep": 1, "t": 7.0}],
            "expected_payoff_episode": None,
        }
    ]
    if invalid_entries:
        debts.append({"content": "无立债时间的债务条目。", "witnesses": []})

    checklist = [
        {
            "q_no": 9,
            "question": "集末钩子怎么留",
            "answer": "在误会最深处切断，留一个未解释的画面。",
            "evidence": _evidence(t=(7.0, 8.0)),
        }
    ]
    if invalid_entries:
        checklist.append(
            {
                "q_no": 10,
                "question": "下一集怎么接",
                "answer": "缺引用的下一集接法。",
                "evidence": None,
            }
        )

    cards = {
        "l2": {
            "ep": 1,
            "beats": beats,
            "ep_function": "定调",
            "ending_hook": {
                "category": "危机",
                "strength": 4,
                "evidence": _evidence(t=(7.0, 8.0)),
            },
            "debt_sugar_net": {
                "type": "debt",
                "content": "角色B误以为角色A背叛，愤怒离场",
                "public_witness": True,
                "evidence": _evidence(t=(5.0, 6.0)),
            },
            "reversal_count": 1,
            "reversal_positions": [2],
            "conflict": False,
        },
        "l3": {
            "debts": debts,
            "info_gaps": [
                {
                    "who_knows_what": "观众知道角色A没背叛，角色B不知道",
                    "when": {"ep": 1, "t": 3.0},
                    "audience_knows_more": True,
                }
            ],
            "villain_escalations": [],
            "victory_rhythm": [],
            "partial": True,
        },
        "l4": {
            "engines": [{"engine": "逆袭", "evidence_eps": [1]}],
            "hook_analysis": {
                "per_episode": [{"ep": 1, "category": "危机", "strength": 4}],
                "intensity_curve_note": "单集以误会危机收尾，强度 4。",
            },
            "hook_distribution": {"危机": 1},
            "hook_distribution_note": "单集样本，分布统计需多集",
            "borrow_checklist": checklist,
            "partial": True,
        },
    }
    if with_l1:
        cards["l1"] = {
            "video_id": 1,
            "ep": 1,
            "cards": [
                {
                    "scene_id": "EP1-S1",
                    "who": ["角色A"],
                    "location": "客厅/白天",
                    "physical_action": "角色A站在门边",
                    "emotion": ["紧张"],
                    "wardrobe_props": ["红色外套"],
                    "shot_type": "中景",
                    "on_screen_text": {},
                    "review": False,
                    "evidence": _evidence(),
                }
            ],
            "skipped": False,
            "skip_reason": "",
            "warnings": [],
        }
    return cards


# ---------- P3 渲染 ----------


def test_render_report_contains_required_sections_and_quality_notes() -> None:
    report = render_report(_video(), _cards(), _meta(), True)

    assert report.startswith("# 《冰球队长与书呆子女孩》拆解报告")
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

    # 节拍表、钩子统计、债务账本都要落成 Markdown 行
    assert "| B1 | 0–4s | 角色A把真相说了一半。 | EP1-S1 |" in report
    assert "| 危机 | 1 |" in report
    assert "| EP1 | 危机 | 4/5 |" in report
    assert "| 角色B误以为角色A背叛 | EP1 6s | 角色C |" in report
    assert "EP1 7s 证据被角色C看见" in report
    assert "9. 集末钩子怎么留" in report

    # 数据卡缺字段必须标未公开，不能编造
    assert "| 发布节奏 | 未公开 |" in report
    assert "| 播放量 | 未公开 |" in report

    # 质量声明：ASR 待核、画面已观察、单集样本
    assert "ASR 待核" in report
    assert "画面观察" in report
    assert "单集样本（partial=true）" in report


def test_render_report_marks_frames_unobserved_without_l1() -> None:
    report = render_report(_video(), _cards(with_l1=False), _meta(), True)
    assert "画面未观察" in report
    assert "报告不含任何画面结论" in report


def test_render_report_skips_conclusions_without_evidence() -> None:
    cards = _cards(invalid_entries=True)
    # 结尾钩子也去掉证据：应从逐集钩子列表消失
    cards["l2"]["ending_hook"]["evidence"] = None

    report = render_report(_video(), cards, _meta(), True)

    assert "无时间引用的编造结论。" not in report
    assert "无立债时间的债务条目。" not in report
    assert "缺引用的下一集接法。" not in report
    assert "逐集结尾钩子" not in report
    # 被剔除数量要如实告知
    assert "另有 1 条节拍缺时间引用" in report
    assert "另有 1 条债务缺立债时间引用" in report
    assert "另有 1 条借鉴清单缺证据引用" in report


# ---------- P4 入库 ----------


@pytest.fixture()
def engine(tmp_path: Path):
    eng = make_engine(f"sqlite:///{tmp_path / 'p3p4.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


def _add_video(session: Session, video_id: int, title: str) -> Video:
    video = Video(
        id=video_id,
        title=title,
        meta_json={"author": "@afterdarkdramas"},
        duration_s=54.753,
    )
    session.add(video)
    session.commit()
    return video


def test_build_show_extracts_hooks_debts_and_is_idempotent(engine) -> None:
    with Session(engine) as session:
        video = _add_video(session, 1, "冰球队长与书呆子女孩")
        show = build_show(video, _cards(), "revision-1", session)

        assert show.video_id == 1
        assert show.title == "冰球队长与书呆子女孩"
        assert show.account == "@afterdarkdramas"
        assert show.partial is True
        assert show.template_version == "v1"
        assert session.scalar(select(func.count()).select_from(Show)) == 1
        assert session.scalar(select(func.count()).select_from(Template)) == 1

        hook = session.scalars(select(Hook)).one()
        assert (hook.ep, hook.category, hook.strength) == (1, "危机", 4)

        debt = session.scalars(select(Debt)).one()
        assert debt.content == "角色B误以为角色A背叛"
        assert "EP1" in debt.established_at and "6" in debt.established_at
        assert debt.witnesses_json == ["角色C"]
        assert debt.expected_payoff_episode is None

        # L1 一张场景卡 + L2/L3/L4 各一行
        assert session.scalar(select(func.count()).select_from(Card)) == 4

        show_id = show.id
        rebuilt = build_show(video, _cards(), "revision-2", session)
        assert rebuilt.id == show_id
        assert session.scalar(select(func.count()).select_from(Show)) == 1
        assert session.scalar(select(func.count()).select_from(Hook)) == 1
        assert session.scalar(select(func.count()).select_from(Debt)) == 1
        assert session.scalar(select(func.count()).select_from(Card)) == 4
        session.refresh(rebuilt)
        assert rebuilt.report_md == "revision-2"


# ---------- 检索与接口 ----------


def _client(engine) -> TestClient:
    app = FastAPI()
    app.include_router(reports_api.router)

    def _override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app)


def test_show_search_matches_title_hook_and_card_text(engine) -> None:
    with Session(engine) as session:
        video_1 = _add_video(session, 1, "冰球队长与书呆子女孩")
        video_2 = _add_video(session, 2, "都市复仇短剧")
        build_show(video_1, _cards(), "report-1", session)

        cards_2 = _cards()
        cards_2["l2"]["ending_hook"]["category"] = "反转"
        cards_2["l2"]["beats"][0]["summary"] = "秘密孩子身份曝光。"
        build_show(video_2, cards_2, "report-2", session)

    client = _client(engine)
    # 新报告默认 pending，爆款库默认列表只含 approved；检索语义用 status=all 验证
    rows = client.get("/api/shows", params={"status": "all"}).json()
    assert [row["title"] for row in rows] == ["都市复仇短剧", "冰球队长与书呆子女孩"]
    first = rows[0]
    assert set(first) == {
        "id",
        "title",
        "account",
        "project_id",
        "partial",
        "review_status",
        "hook_categories",
        "engines",
        "created_at",
    }
    assert first["project_id"] is None
    assert first["review_status"] == "pending"
    assert first["hook_categories"] == ["反转"]
    assert first["engines"] == ["逆袭"]
    assert isinstance(first["created_at"], str)

    assert [
        row["title"]
        for row in client.get(
            "/api/shows", params={"q": "冰球", "status": "all"}
        ).json()
    ] == ["冰球队长与书呆子女孩"]
    # 「反转」是第二部剧的钩子分类，同时写在它的卡片文本里
    assert [
        row["title"]
        for row in client.get(
            "/api/shows", params={"q": "反转", "status": "all"}
        ).json()
    ] == ["都市复仇短剧"]
    # 「真相说了一半」只出现在第一部的卡片文本，命中说明 SQLite LIKE 能读中文原文
    assert [
        row["title"]
        for row in client.get(
            "/api/shows", params={"q": "真相说了一半", "status": "all"}
        ).json()
    ] == ["冰球队长与书呆子女孩"]
    assert (
        client.get(
            "/api/shows", params={"q": "完全不存在的关键词", "status": "all"}
        ).json()
        == []
    )

    detail = client.get(f"/api/shows/{first['id']}").json()
    assert detail["report"] == "report-2"
    assert detail["meta"]["account"] == "@afterdarkdramas"
    assert client.get("/api/shows/9999").status_code == 404


def test_generate_report_uses_existing_cards_and_is_idempotent(engine, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with Session(engine) as session:
        _add_video(session, 1, "冰球队长与书呆子女孩")

    work_dir = tmp_path / "work" / "1"
    cards_dir = work_dir / "cards"
    cards_dir.mkdir(parents=True)
    cards = _cards()
    for layer, filename in (
        ("l1", "l1.json"),
        ("l2", "l2.json"),
        ("l3", "l3.json"),
        ("l4", "l4.json"),
    ):
        (cards_dir / filename).write_text(
            json.dumps(cards[layer], ensure_ascii=False), encoding="utf-8"
        )
    (work_dir / "episodes.json").write_text(
        json.dumps(
            {
                "ep": 1,
                "coverage_level": "high",
                "subtitle_sources": ["asr"],
                "asr_pending_review": True,
                "scenes": [],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    client = _client(engine)
    response = client.post("/api/videos/1/report")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"show_id", "report", "partial", "title"}
    assert body["partial"] is True
    assert body["title"] == "冰球队长与书呆子女孩"
    assert "## 质量声明" in body["report"]

    again = client.post("/api/videos/1/report")
    assert again.status_code == 200
    assert again.json()["show_id"] == body["show_id"]
    # 新报告默认待审核，默认爆款库列表看不到；status=all 才能确认入库幂等
    assert client.get("/api/shows").json() == []
    assert len(client.get("/api/shows", params={"status": "all"}).json()) == 1


def test_generate_report_without_model_config_returns_409(engine, tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(settings, "data_dir", tmp_path)
    with Session(engine) as session:
        _add_video(session, 1, "冰球队长与书呆子女孩")

    work_dir = tmp_path / "work" / "1"
    (work_dir / "frames").mkdir(parents=True)
    (work_dir / "episodes.json").write_text(
        json.dumps(
            {
                "ep": 1,
                "coverage_level": "high",
                "scenes": [
                    {
                        "id": "EP1-S1",
                        "start": 0.0,
                        "end": 4.0,
                        "subtitle": ["你走吧"],
                        "asr_text": "你走吧",
                        "frames": [],
                    }
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    client = _client(engine)
    response = client.post("/api/videos/1/report")
    assert response.status_code == 409
    assert response.json()["detail"] == "请先在设置页配置模型服务"


def test_generate_report_missing_video_returns_404(engine) -> None:
    client = _client(engine)
    response = client.post("/api/videos/999/report")
    assert response.status_code == 404
    assert response.json()["detail"] == "视频不存在"
