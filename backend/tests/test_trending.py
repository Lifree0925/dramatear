"""TikTok 热播榜后端测试：主动导入的会话、Netscape 格式、API 契约与任务状态。

全部离线：浏览器、yt-dlp、import_video 都在测试里替换掉，避免测试依赖登录态。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import Error as PlaywrightError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.api import trending as trending_api
from app.core.config import settings
from app.core.database import Base, get_db, make_engine
from app.models.project import Project
from app.models.video import Video
from app.trending import cache
from app.trending import cookies as cookies_mod
from app.trending import download as download_mod
from app.trending import scraper
from app.trending.cookies import (
    AUTH_ERROR_MESSAGE,
    TrendingAuthError,
    sync_cookiefile,
)
from app.trending.scraper import TrendingFetchError

@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data_dir = tmp_path / "dt_data"
    data_dir.mkdir()
    monkeypatch.setattr(settings, "data_dir", data_dir)
    with cookies_mod._lock:
        cookies_mod._state.update(configured=False, binding=False, browser=None, error=None)
        cookies_mod._thread = None
        cookies_mod._cancel.clear()
    return data_dir


def test_browser_session_stays_in_profile_and_unbind_removes_it(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    profile = cookies_mod._profile_path("edge")
    profile.mkdir(parents=True)
    (profile / "Preferences").write_text("synthetic browser state")
    cookies = [{
        "domain": ".tiktok.com", "name": "sessionid", "value": "synthetic-value",
        "path": "/", "secure": True, "httpOnly": True,
    }]
    cookies_mod._save_browser_marker("edge")
    browser_cookies = cookies_mod._browser_cookies
    monkeypatch.setattr(cookies_mod, "_browser_cookies", lambda: ("edge", cookies))
    assert cookies_mod.session_state()["configured"] is True
    assert cookies_mod.session_state()["browser"] == "edge"
    cookie_text = sync_cookiefile()
    assert "synthetic-value" in cookie_text
    assert cookies_mod.get_playwright_cookies() == cookies
    assert not (settings.data_dir / "trending" / "session.txt").exists()

    cookies_mod.remove_session()
    assert not cookies_mod._browser_marker_path().exists()
    assert not profile.exists()
    assert cookies_mod.session_state()["configured"] is False
    monkeypatch.setattr(cookies_mod, "_browser_cookies", browser_cookies)
    with pytest.raises(TrendingAuthError, match=AUTH_ERROR_MESSAGE):
        sync_cookiefile()


def test_browser_session_api_starts_only_supported_browsers(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[str] = []
    monkeypatch.setattr(trending_api, "start_binding", lambda browser: calls.append(browser) or {
        "configured": False, "binding": True, "browser": browser, "error": None,
    })
    url = "/api/trending/session"
    assert client.get(url).json()["configured"] is False
    for browser in ("chrome", "edge"):
        response = client.post(url, json={"browser": browser})
        assert response.status_code == 202
        assert response.json()["binding"] is True
    invalid = client.post(url, json={"browser": "default"})
    assert invalid.status_code == 422
    assert calls == ["chrome", "edge"]


def test_ranking_cache_ttl_and_roundtrip(monkeypatch: pytest.MonkeyPatch) -> None:
    payload = {"fetched_at": "2026-12-03T00:00:00+00:00", "updated_label": None, "items": []}
    cache.save_ranking(payload)
    assert cache.load_ranking() == payload

    path = cache.ranking_cache_path()
    old = time.time() - cache.RANKING_CACHE_TTL - 5
    import os

    os.utime(path, (old, old))
    assert cache.load_ranking() is None


def test_parse_ranking_matches_real_payload_shape() -> None:
    payload = {
        "dramaList": [
            {
                "dramaID": 7712017869063869446,
                "dramaName": "La Abuela del Mandado",
                "numVideos": 60,
                "numWatched": "150306081",
                "themes": [{"tagVal": "Mistaken Identities"}],
                "cover": {"urlList": ["https://img.example/cover.jpg"]},
                "author": {"user": {"nickname": "ReinaVenganza"}},
                "firstEpisodeItemInfo": {
                    "id": 7712042364063255828,
                    "author": {"uniqueId": "reinavenganza"},
                },
            }
        ]
    }
    items = scraper._parse_ranking(payload)
    assert items == [
        {
            "rank": 1,
            "drama_id": "7712017869063869446",
            "title": "La Abuela del Mandado",
            "episodes": 60,
            "plays": 150306081,
            "plays_label": "150.3M",
            "themes": ["Mistaken Identities"],
            "themes_zh": ["身份误会"],
            "cover": "https://img.example/cover.jpg",
            "author": "ReinaVenganza",
            "author_unique_id": "reinavenganza",
            "first_item_id": "7712042364063255828",
        }
    ]


class _FakeChromium:
    def __init__(self, failures: int = 0) -> None:
        self.calls: list[dict] = []
        self.failures = failures

    def launch(self, **kwargs):
        self.calls.append(kwargs)
        if len(self.calls) <= self.failures:
            raise PlaywrightError("launch failed")
        return "browser"


def _fake_playwright(chromium: _FakeChromium) -> SimpleNamespace:
    return SimpleNamespace(chromium=chromium)


def test_browser_launch_kwargs_uses_msedge_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scraper.sys, "platform", "win32")
    kwargs = scraper._browser_launch_kwargs()
    assert kwargs["channel"] == "msedge"
    assert kwargs["headless"] is True


def test_browser_launch_kwargs_defaults_to_chromium_elsewhere(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scraper.sys, "platform", "linux")
    kwargs = scraper._browser_launch_kwargs()
    assert "channel" not in kwargs
    assert kwargs["headless"] is True


def test_launch_browser_falls_back_to_bundled_chromium_on_windows(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scraper.sys, "platform", "win32")
    chromium = _FakeChromium(failures=1)
    assert scraper._launch_browser(_fake_playwright(chromium)) == "browser"
    assert chromium.calls[0]["channel"] == "msedge"
    assert "channel" not in chromium.calls[1]


def test_launch_browser_windows_without_any_browser_raises_edge_hint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scraper.sys, "platform", "win32")
    chromium = _FakeChromium(failures=2)
    with pytest.raises(TrendingFetchError) as excinfo:
        scraper._launch_browser(_fake_playwright(chromium))
    assert str(excinfo.value) == "未找到可用浏览器：请安装 Microsoft Edge 后重试"
    assert len(chromium.calls) == 2


def test_launch_browser_non_windows_does_not_retry_without_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(scraper.sys, "platform", "linux")
    chromium = _FakeChromium(failures=1)
    with pytest.raises(TrendingFetchError):
        scraper._launch_browser(_fake_playwright(chromium))
    assert len(chromium.calls) == 1
    assert "channel" not in chromium.calls[0]


def test_parse_episode_items_assigns_sequential_episodes() -> None:
    payload = {
        "itemList": [
            {"id": "111", "desc": "Cap1"},
            {"id": "222", "desc": ""},
            {"id": "", "desc": "跳过"},
        ]
    }
    assert scraper._parse_episode_items(payload) == [
        {"ep": 1, "item_id": "111", "title": "Cap1"},
        {"ep": 2, "item_id": "222", "title": "第2集"},
    ]


@pytest.fixture()
def client() -> TestClient:
    app = FastAPI()
    app.include_router(trending_api.router)
    return TestClient(app)


def test_ranking_api_contract(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: dict[str, bool] = {}

    def fake_fetch_ranking(*, refresh: bool = False) -> dict:
        calls["refresh"] = refresh
        return {
            "fetched_at": "2026-12-03T00:00:00+00:00",
            "updated_label": "Updated on Dec 2, 14:00",
            "from_cache": True,
            "items": [{"rank": 1, "title": "剧"}],
        }

    monkeypatch.setattr(trending_api, "fetch_ranking", fake_fetch_ranking)
    response = client.get("/api/trending/shortdrama?refresh=true")
    assert response.status_code == 200
    body = response.json()
    assert body["from_cache"] is True
    assert body["updated_label"] == "Updated on Dec 2, 14:00"
    assert body["items"][0]["rank"] == 1
    assert calls == {"refresh": True}


def test_ranking_api_auth_error_is_409(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_fetch_ranking(*, refresh: bool = False) -> dict:
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)

    monkeypatch.setattr(trending_api, "fetch_ranking", fake_fetch_ranking)
    response = client.get("/api/trending/shortdrama")
    assert response.status_code == 409
    assert response.json()["detail"] == AUTH_ERROR_MESSAGE


def test_ranking_api_fetch_error_is_502(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_fetch_ranking(*, refresh: bool = False) -> dict:
        raise TrendingFetchError("抓取失败：网络异常")

    monkeypatch.setattr(trending_api, "fetch_ranking", fake_fetch_ranking)
    response = client.get("/api/trending/shortdrama")
    assert response.status_code == 502
    assert response.json()["detail"] == "抓取失败：网络异常"


def test_episodes_api_forwards_params(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict = {}

    def fake_fetch_episodes(drama_id, first_item_id=None, author_unique_id=None):
        captured.update(
            drama_id=drama_id,
            first_item_id=first_item_id,
            author_unique_id=author_unique_id,
        )
        return {
            "episodes": [{"ep": 1, "item_id": "111", "title": "第1集"}],
            "fallback": True,
        }

    monkeypatch.setattr(trending_api, "fetch_episodes", fake_fetch_episodes)
    response = client.get(
        "/api/trending/shortdrama/7712017869063869446/episodes"
        "?first_item_id=111&author_unique_id=reinavenganza"
    )
    assert response.status_code == 200
    assert response.json()["fallback"] is True
    assert captured == {
        "drama_id": "7712017869063869446",
        "first_item_id": "111",
        "author_unique_id": "reinavenganza",
    }


def test_download_api_creates_job(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: dict = {}

    def fake_create(db_factory, title, episodes, project_id=None):
        captured.update(
            db_factory=db_factory,
            title=title,
            episodes=episodes,
            project_id=project_id,
        )
        return "job123"

    monkeypatch.setattr(trending_api, "create_download_job", fake_create)
    response = client.post(
        "/api/trending/download",
        json={
            "drama_id": "7712017869063869446",
            "title": "La Abuela del Mandado",
            "episodes": [
                {"ep": 1, "item_id": "111", "author_unique_id": "reinavenganza"}
            ],
        },
    )
    assert response.status_code == 201
    assert response.json() == {"job_id": "job123"}
    assert captured["title"] == "La Abuela del Mandado"
    assert captured["episodes"][0]["item_id"] == "111"
    assert captured["project_id"] is None


@pytest.mark.parametrize("episode_count", [0, 11])
def test_download_api_rejects_episode_count(
    client: TestClient, episode_count: int
) -> None:
    response = client.post(
        "/api/trending/download",
        json={
            "drama_id": "1",
            "title": "剧",
            "episodes": [
                {"ep": index + 1, "item_id": str(index), "author_unique_id": "a"}
                for index in range(episode_count)
            ],
        },
    )
    assert response.status_code == 422


def test_download_api_rejects_invalid_fields(client: TestClient) -> None:
    response = client.post(
        "/api/trending/download",
        json={
            "drama_id": "1",
            "title": "剧",
            "episodes": [{"ep": 0, "item_id": "", "author_unique_id": ""}],
        },
    )
    assert response.status_code == 422


def test_download_job_api_contract(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = {
        "job_id": "job123",
        "status": "running",
        "total": 1,
        "done": 0,
        "items": [{"ep": 1, "status": "downloading", "error": None, "video_id": None}],
    }
    monkeypatch.setattr(trending_api, "get_download_job", lambda job_id: job)
    response = client.get("/api/trending/download/job123")
    assert response.status_code == 200
    assert response.json()["items"][0]["status"] == "downloading"

    monkeypatch.setattr(trending_api, "get_download_job", lambda job_id: None)
    response = client.get("/api/trending/download/missing")
    assert response.status_code == 404
    assert response.json()["detail"] == "下载任务不存在"


def _wait_job(job_id: str, timeout: float = 3.0) -> dict:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        job = download_mod.get_download_job(job_id)
        if job is not None and job["status"] != "running":
            return job
        time.sleep(0.02)
    raise AssertionError("下载任务未在预期时间内结束")


def test_download_job_marks_partial_failure(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    cookie = "# Netscape HTTP Cookie File\n"
    monkeypatch.setattr(download_mod, "sync_cookiefile", lambda: cookie)

    def fake_download_one(
        db_factory, cookie_path, drama_title, episode, work_dir, project_id=None
    ):
        if episode["ep"] == 2:
            raise RuntimeError("该集不可用")
        return 77, None

    monkeypatch.setattr(download_mod, "_download_one", fake_download_one)
    job_id = download_mod.create_download_job(
        lambda: None,
        "剧",
        [
            {"ep": 1, "item_id": "111", "author_unique_id": "author"},
            {"ep": 2, "item_id": "222", "author_unique_id": "author"},
        ],
    )
    job = _wait_job(job_id)
    assert job["status"] == "done"
    assert job["project_id"] is None
    assert job["total"] == 2
    assert job["done"] == 2
    assert job["items"][0]["status"] == "done"
    assert job["items"][0]["video_id"] == 77
    assert job["items"][1]["status"] == "failed"
    assert "下载失败" in job["items"][1]["error"]


def test_download_job_without_login_marks_items_failed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def fake_sync_cookiefile():
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)

    monkeypatch.setattr(download_mod, "sync_cookiefile", fake_sync_cookiefile)
    job_id = download_mod.create_download_job(
        lambda: None,
        "剧",
        [{"ep": 1, "item_id": "111", "author_unique_id": "author"}],
    )
    job = _wait_job(job_id)
    assert job["status"] == "done"
    assert job["items"][0]["status"] == "failed"
    assert job["items"][0]["error"] == AUTH_ERROR_MESSAGE


def test_get_download_job_unknown_returns_none() -> None:
    assert download_mod.get_download_job("not-exists") is None


@pytest.fixture()
def engine(tmp_path: Path):
    eng = make_engine(f"sqlite:///{tmp_path / 'trending-project.db'}")
    Base.metadata.create_all(eng)
    yield eng
    eng.dispose()


@pytest.fixture()
def session_factory(engine):
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _create_project(session_factory, title: str = "榜单剧") -> int:
    with session_factory() as db:
        project = Project(title=title)
        db.add(project)
        db.commit()
        db.refresh(project)
        return project.id


def _db_client(engine) -> TestClient:
    app = FastAPI()
    app.include_router(trending_api.router)

    def _override_db():
        with Session(engine) as session:
            yield session

    app.dependency_overrides[get_db] = _override_db
    return TestClient(app)


def test_download_api_forwards_project_id(
    engine, session_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    project_id = _create_project(session_factory)
    captured: dict = {}

    def fake_create(db_factory, title, episodes, project_id=None):
        captured["project_id"] = project_id
        return "job123"

    monkeypatch.setattr(trending_api, "create_download_job", fake_create)
    response = _db_client(engine).post(
        "/api/trending/download",
        json={
            "drama_id": "1",
            "title": "剧",
            "project_id": project_id,
            "episodes": [{"ep": 1, "item_id": "111", "author_unique_id": "a"}],
        },
    )
    assert response.status_code == 201
    assert response.json() == {"job_id": "job123"}
    assert captured["project_id"] == project_id


def test_download_api_unknown_project_returns_404(
    engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    called = False

    def fake_create(*args, **kwargs):
        nonlocal called
        called = True
        return "job123"

    monkeypatch.setattr(trending_api, "create_download_job", fake_create)
    response = _db_client(engine).post(
        "/api/trending/download",
        json={
            "drama_id": "1",
            "title": "剧",
            "project_id": 999,
            "episodes": [{"ep": 1, "item_id": "111", "author_unique_id": "a"}],
        },
    )
    assert response.status_code == 404
    assert response.json()["detail"] == "项目不存在"
    assert called is False


class _FakeYDL:
    def __init__(self, options: dict) -> None:
        self.options = options

    def __enter__(self) -> "_FakeYDL":
        return self

    def __exit__(self, *args) -> bool:
        return False

    def extract_info(self, url: str, download: bool = True) -> dict:
        item_id = url.rsplit("/", 1)[-1]
        outtmpl = str(self.options["outtmpl"])
        path = Path(outtmpl.replace("%(id)s", item_id).replace("%(ext)s", "mp4"))
        path.write_bytes(b"fake-video")
        return {"id": item_id}


def _patch_offline_download(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    *,
    failing_ep: int | None = None,
) -> None:
    cookie = "# Netscape HTTP Cookie File\n"
    monkeypatch.setattr(download_mod, "sync_cookiefile", lambda: cookie)
    monkeypatch.setattr(download_mod, "YoutubeDL", _FakeYDL)

    def fake_import_video(source, db):
        if failing_ep is not None and source.title.endswith(f"EP{failing_ep}"):
            raise RuntimeError("导入失败")
        video = Video(
            title=source.title,
            source_type="local",
            file_path=source.path,
            status="downloaded",
        )
        db.add(video)
        db.commit()
        db.refresh(video)
        return video

    monkeypatch.setattr(download_mod, "import_video", fake_import_video)


def test_download_job_attaches_videos_to_project(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, session_factory
) -> None:
    _patch_offline_download(monkeypatch, tmp_path)
    project_id = _create_project(session_factory)
    job_id = download_mod.create_download_job(
        session_factory,
        "剧",
        [
            {"ep": 1, "item_id": "111", "author_unique_id": "author"},
            {"ep": 3, "item_id": "333", "author_unique_id": "author"},
        ],
        project_id=project_id,
    )
    job = _wait_job(job_id)
    assert job["project_id"] == project_id
    assert [item["status"] for item in job["items"]] == ["done", "done"]
    with session_factory() as db:
        videos = db.execute(select(Video).order_by(Video.ep_no)).scalars().all()
    assert [(video.project_id, video.ep_no) for video in videos] == [
        (project_id, 1),
        (project_id, 3),
    ]


def test_download_job_failed_episode_not_attached(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, session_factory
) -> None:
    _patch_offline_download(monkeypatch, tmp_path, failing_ep=2)
    project_id = _create_project(session_factory)
    job_id = download_mod.create_download_job(
        session_factory,
        "剧",
        [
            {"ep": 1, "item_id": "111", "author_unique_id": "author"},
            {"ep": 2, "item_id": "222", "author_unique_id": "author"},
        ],
        project_id=project_id,
    )
    job = _wait_job(job_id)
    assert [item["status"] for item in job["items"]] == ["done", "failed"]
    with session_factory() as db:
        videos = db.execute(select(Video)).scalars().all()
    assert [(video.project_id, video.ep_no) for video in videos] == [(project_id, 1)]


def test_download_job_skips_attachment_when_project_full(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, session_factory
) -> None:
    _patch_offline_download(monkeypatch, tmp_path)
    project_id = _create_project(session_factory)
    with session_factory() as db:
        for ep in range(1, 11):
            db.add(
                Video(
                    title=f"第{ep}集",
                    project_id=project_id,
                    ep_no=ep,
                    status="downloaded",
                )
            )
        db.commit()

    job_id = download_mod.create_download_job(
        session_factory,
        "剧",
        [{"ep": 11, "item_id": "111", "author_unique_id": "author"}],
        project_id=project_id,
    )
    job = _wait_job(job_id)
    item = job["items"][0]
    assert item["status"] == "done"
    assert "项目已满" in item["error"]
    with session_factory() as db:
        unattached = db.execute(
            select(Video).where(Video.project_id.is_(None))
        ).scalars().all()
    assert len(unattached) == 1
    assert unattached[0].ep_no is None
