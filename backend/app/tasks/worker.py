"""单 Worker 拆解编排：持久化队列 + 阶段状态机 + 断点续跑。

本地单机只跑一个 Worker，避免并发调用模型触发限流。任务阶段与进度逐段落库；
进程重启后扫描 pending/running/retrying 任务继续跑，已落盘的阶段产物自然跳过。

cancel 只改状态不杀线程：模型调用本身不可中断，Worker 在每个阶段/子层边界
检查取消标记，跑完当前调用后自然停下。
"""

from __future__ import annotations

import json
import logging
import threading
import time
from pathlib import Path

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.llm.errors import ConfigurationError
from app.models.project import Project
from app.models.task import Task
from app.models.video import Video
from app.pipeline.p1_preprocess.preprocess import preprocess_video
from app.pipeline.p2_analyze.analyze import analyze_video
from app.pipeline.p2_analyze.analyze_project import (
    analyze_project,
    load_project_videos,
    project_cards_dir,
)
from app.pipeline.p3_render.render import (
    DEFAULT_REPORT_TEMPLATE,
    load_cards,
    render_project_report,
    render_report,
)
from app.pipeline.p4_library.library import build_show, ensure_default_template
from app.tasks.snapshot import SnapshotSettingsSession

logger = logging.getLogger(__name__)


class TaskStageError(RuntimeError):
    """任务阶段质量门失败：消息面向用户，由 _handle_failure 直接落库。"""

ACTIVE_STATUSES = ("pending", "running", "retrying")
TERMINAL_STAGES = ("done", "failed", "canceled")

PROGRESS_PREPROCESS = 40
PROGRESS_ANALYZE = 85
PROGRESS_RENDER = 92
PROGRESS_DONE = 100

# 项目分析阶段 40-85 的内部比例：集级 L1/L2 占 40-80，L3/L4 聚合占 80-85
PROJECT_EPISODE_PROGRESS_END = 80

# analyze_video 内部按 L1→L4 落盘卡片；Worker 只能从文件出现顺序推断子层进度。
_ANALYSIS_STEPS = (("l1.json", 50), ("l2.json", 65), ("l3.json", 75), ("l4.json", 85))
_STAGE_NAMES = {"preprocessing": "预处理", "analyzing": "AI 拆解", "rendering": "渲染入库"}

_UNSET = object()


class TaskWorker:
    """串行执行任务的后台线程，可注入 session factory 便于测试。"""

    def __init__(self, session_factory=SessionLocal, poll_interval: float = 0.5) -> None:
        self._session_factory = session_factory
        self._poll_interval = poll_interval
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._thread: threading.Thread | None = None

    # ---------- 生命周期 ----------

    def start(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop, name="dramatear-task-worker", daemon=True
        )
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout)

    def wake(self) -> None:
        """创建/重试任务后立即唤醒，避免空等轮询间隔。"""
        self._wake.set()

    # ---------- 主循环 ----------

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                worked = self.run_once()
            except Exception:  # noqa: BLE001 Worker 线程不能因单次异常退出
                logger.exception("任务 Worker 循环异常")
                worked = False
            if not worked:
                self._wake.wait(self._poll_interval)
                self._wake.clear()

    def run_once(self) -> bool:
        """领取并执行一条任务；返回是否真的处理了任务（供测试与循环使用）。"""
        with self._session_factory() as db:
            task_id = self._claim_next(db)
        if task_id is None:
            return False
        self._execute(task_id)
        return True

    def _claim_next(self, db: Session) -> int | None:
        while True:
            task = db.execute(
                select(Task)
                .where(Task.status.in_(ACTIVE_STATUSES))
                # 先来先跑；created_at 同秒时用 id 保证稳定顺序
                .order_by(Task.created_at.asc(), Task.id.asc())
                .limit(1)
            ).scalar_one_or_none()
            if task is None:
                return None

            # 状态与阶段不一致的脏数据（例如状态没来得及收尾）直接收敛，
            # 否则会被反复领取。
            if task.stage in TERMINAL_STAGES:
                task.status = task.stage
                db.commit()
                continue

            task.status = "running"
            db.commit()
            return task.id

    # ---------- 单任务执行 ----------

    def _execute(self, task_id: int) -> None:
        with self._session_factory() as db:
            task = db.get(Task, task_id)
            # 领取后、执行前可能被取消
            if task is None or task.status != "running":
                return

            # 项目任务没有单一视频，走多集编排；单集任务保持原路径
            if task.project_id is not None:
                self._execute_project(db, task_id, task)
            else:
                self._execute_video(db, task_id, task)

    def _execute_video(self, db: Session, task_id: int, task: Task) -> None:
        snapshot = (
            task.config_snapshot_json
            if isinstance(task.config_snapshot_json, dict)
            else {}
        )
        stage = task.stage if task.stage in _STAGE_NAMES else "preprocessing"
        progress = max(0, min(100, int(task.progress or 0)))

        video = db.get(Video, task.video_id)
        if video is None:
            self._handle_failure(
                db, task_id, "preprocessing", RuntimeError("关联视频不存在，无法执行拆解任务")
            )
            return

        try:
            # 预处理：状态已标记且产物在盘上才算完成；asr_missing 的降级产物同样接受
            if not self._preprocess_ready(video):
                if not self._update(db, task_id, stage="preprocessing", progress=progress):
                    return
                stage = "preprocessing"
                self._run_preprocess(db, video)
                progress = max(progress, PROGRESS_PREPROCESS)
                if not self._update(db, task_id, stage="preprocessing", progress=progress):
                    return

            if self._is_canceled(db, task_id):
                return

            # AI 拆解：L2 集卡是报告的最小可用产物，存在则视为已完成，
            # 崩溃恢复时不会重复计费。
            if not self._analysis_ready(video.id):
                progress = max(progress, PROGRESS_PREPROCESS)
                if not self._update(db, task_id, stage="analyzing", progress=progress):
                    return
                stage = "analyzing"
                outcome = self._run_analysis(db, task_id, video, snapshot)
                if outcome != "done":
                    return
                progress = max(progress, PROGRESS_ANALYZE)
                if not self._update(db, task_id, stage="analyzing", progress=progress):
                    return
                if not self._analysis_ready(video.id):
                    raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

            if self._is_canceled(db, task_id):
                return

            progress = max(progress, PROGRESS_ANALYZE)
            if not self._update(db, task_id, stage="rendering", progress=progress):
                return
            stage = "rendering"
            self._run_render(db, task_id, video)
            self._update(
                db, task_id, stage="done", progress=PROGRESS_DONE, status="done", error=None
            )
        except Exception as exc:  # noqa: BLE001 单任务失败必须落库而不是打死 Worker
            logger.exception("拆解任务 %s 在 %s 阶段失败", task_id, stage)
            self._handle_failure(db, task_id, stage, exc)

    def _execute_project(self, db: Session, task_id: int, task: Task) -> None:
        """多集项目任务：逐集预处理 → 逐集 L1/L2 + 项目聚合 → 渲染入库。"""

        snapshot = (
            task.config_snapshot_json
            if isinstance(task.config_snapshot_json, dict)
            else {}
        )
        stage = task.stage if task.stage in _STAGE_NAMES else "preprocessing"
        progress = max(0, min(100, int(task.progress or 0)))

        project = db.get(Project, task.project_id)
        if project is None:
            self._handle_failure(
                db, task_id, "preprocessing", RuntimeError("关联项目不存在，无法执行拆解任务")
            )
            return

        try:
            videos = load_project_videos(db, project.id)
            if not videos:
                raise TaskStageError("项目还没有集，请先添加视频")

            # 项目状态随任务流转：执行中 analyzing、成功 done、失败回 ready 可重试
            if project.status != "analyzing":
                project.status = "analyzing"
                db.commit()

            # 预处理 0-40：按集均分进度，单集失败即整体失败（与单集链路一致）
            if not self._update(db, task_id, stage="preprocessing", progress=progress):
                return
            stage = "preprocessing"
            for index, video in enumerate(videos, start=1):
                if not self._preprocess_ready(video):
                    self._run_preprocess(db, video)
                progress = max(progress, int(PROGRESS_PREPROCESS * index / len(videos)))
                if not self._update(db, task_id, stage="preprocessing", progress=progress):
                    return
                if self._is_canceled(db, task_id):
                    return

            # 拆解 40-85：analyze_project 自身按集跳过已完成产物，重复执行只补缺
            if not self._project_analysis_ready(project.id, videos):
                progress = max(progress, PROGRESS_PREPROCESS)
                if not self._update(db, task_id, stage="analyzing", progress=progress):
                    return
                stage = "analyzing"
                outcome = self._run_project_analysis(
                    db, task_id, project, videos, snapshot
                )
                if outcome != "done":
                    return
                progress = max(progress, PROGRESS_ANALYZE)
                if not self._update(db, task_id, stage="analyzing", progress=progress):
                    return
                if not self._project_analysis_ready(project.id, videos):
                    raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

            if self._is_canceled(db, task_id):
                return

            progress = max(progress, PROGRESS_ANALYZE)
            if not self._update(db, task_id, stage="rendering", progress=progress):
                return
            stage = "rendering"
            self._run_project_render(db, task_id, project, videos)
            project.status = "done"
            db.commit()
            self._update(
                db, task_id, stage="done", progress=PROGRESS_DONE, status="done", error=None
            )
        except Exception as exc:  # noqa: BLE001 单任务失败必须落库而不是打死 Worker
            logger.exception("项目拆解任务 %s 在 %s 阶段失败", task_id, stage)
            project.status = "ready"
            db.commit()
            self._handle_failure(db, task_id, stage, exc)

    def _run_preprocess(self, db: Session, video: Video) -> None:
        try:
            preprocess_video(video, force=False, db=db)
        except Exception as exc:
            # 与同步预处理接口保持一致，让视频列表也能看到失败原因
            video.status = "failed"
            video.error = f"预处理失败：{exc}"[:2000]
            db.commit()
            raise
        video.status = "preprocessed"
        video.error = None
        db.commit()

    def _run_analysis(
        self, db: Session, task_id: int, video: Video, snapshot: dict
    ) -> str:
        """跑 analyze_video，同时轮询卡片文件更新子层进度。

        分析放在独立线程只是因为 P2 没有进度回调；主线程不杀它，取消后仍等
        当前模型调用结束。analyze_video 的 db 参数只用快照伪 Session，
        真正的数据库会话留在 Worker 线程，避免跨线程使用 Session。
        """
        outcome: dict[str, object] = {}

        def _target() -> None:
            try:
                outcome["summary"] = analyze_video(video, SnapshotSettingsSession(snapshot))
            except Exception as exc:  # noqa: BLE001 线程内异常必须带回主线程落库
                outcome["error"] = exc

        thread = threading.Thread(
            target=_target, name=f"dramatear-analyze-{task_id}", daemon=True
        )
        started_at = time.time()
        thread.start()
        last_progress = PROGRESS_PREPROCESS

        while thread.is_alive():
            if self._stop.is_set():
                # 进程正在退出：任务保持 running，下次启动从阶段产物续跑
                logger.info("Worker 停止中，任务 %s 的分析保持 running", task_id)
                return "stopped"
            if self._is_canceled(db, task_id):
                # 模型调用不可中断，等它自然结束；期间不再写库
                thread.join()
                return "canceled"

            layer_progress = self._analysis_progress(video.id, started_at)
            if layer_progress > last_progress:
                last_progress = layer_progress
                if not self._update(
                    db, task_id, stage="analyzing", progress=layer_progress
                ):
                    thread.join()
                    return "canceled"
            thread.join(0.3)

        thread.join()
        error = outcome.get("error")
        if isinstance(error, Exception):
            raise error

        # 质量门：L2 无产出、或 L3/L4 失败，报告会缺关键章节，
        # 不能静默标 done——任务失败并给出具体层与原因
        summary = outcome.get("summary")
        if isinstance(summary, dict):
            if not summary.get("l2_count"):
                raise TaskStageError("L2 集卡未产出，请检查模型服务后重试")
            fatal = [
                item
                for item in summary.get("errors") or []
                if isinstance(item, dict) and item.get("layer") in ("L3", "L4")
            ]
            if fatal:
                layer = fatal[0].get("layer")
                detail = str(fatal[0].get("error") or "未知错误")
                raise TaskStageError(f"{layer} 层调用失败（{detail}），请检查模型服务后重试")
        return "done"

    def _run_render(self, db: Session, task_id: int, video: Video) -> None:
        cards = load_cards(self._cards_dir(video.id))
        if not cards.get("l2"):
            raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

        episode = self._load_episode_info(video.id)
        template = ensure_default_template(db)
        report = render_report(
            video,
            cards,
            self._report_meta(video, episode),
            self._partial(cards),
            template_text=template.render_template or DEFAULT_REPORT_TEMPLATE,
        )
        # 渲染已完成、入库前再写一次进度；若期间被取消，条件更新会拒绝，
        # 此时不再入库，保持「完成当前阶段后自然停」的取消语义。
        if not self._update(db, task_id, stage="rendering", progress=PROGRESS_RENDER):
            return
        build_show(video, cards, report, db)

    def _run_project_analysis(
        self,
        db: Session,
        task_id: int,
        project: Project,
        videos: list[Video],
        snapshot: dict,
    ) -> str:
        """跑 analyze_project，并按集卡/聚合文件出现情况更新子进度。

        与单集路径一样放独立线程只因 P2 没有进度回调；分析线程内新建数据库
        会话读取项目视频，模型配置仍由快照伪 Session 隔离。
        """

        outcome: dict[str, object] = {}

        def _target() -> None:
            try:
                with self._session_factory() as analysis_db:
                    outcome["summary"] = analyze_project(
                        project, analysis_db, SnapshotSettingsSession(snapshot)
                    )
            except Exception as exc:  # noqa: BLE001 线程内异常必须带回主线程落库
                outcome["error"] = exc

        thread = threading.Thread(
            target=_target, name=f"dramatear-analyze-project-{task_id}", daemon=True
        )
        video_ids = [video.id for video in videos]
        thread.start()
        last_progress = PROGRESS_PREPROCESS

        while thread.is_alive():
            if self._stop.is_set():
                logger.info("Worker 停止中，项目任务 %s 的分析保持 running", task_id)
                return "stopped"
            if self._is_canceled(db, task_id):
                thread.join()
                return "canceled"

            layer_progress = self._project_analysis_progress(project.id, video_ids)
            if layer_progress > last_progress:
                last_progress = layer_progress
                if not self._update(
                    db, task_id, stage="analyzing", progress=layer_progress
                ):
                    thread.join()
                    return "canceled"
            thread.join(0.3)

        thread.join()
        error = outcome.get("error")
        if isinstance(error, Exception):
            raise error

        # 质量门与单集一致：无 L2 或 L3/L4 失败都会让报告缺关键章节
        summary = outcome.get("summary")
        if isinstance(summary, dict):
            if not summary.get("l2_count"):
                raise TaskStageError("L2 集卡未产出，请检查模型服务后重试")
            fatal = [
                item
                for item in summary.get("errors") or []
                if isinstance(item, dict) and item.get("layer") in ("L3", "L4")
            ]
            if fatal:
                layer = fatal[0].get("layer")
                detail = str(
                    fatal[0].get("message") or fatal[0].get("error") or "未知错误"
                )
                raise TaskStageError(
                    f"{layer} 层调用失败（{detail}），请检查模型服务后重试"
                )
        return "done"

    def _run_project_render(
        self, db: Session, task_id: int, project: Project, videos: list[Video]
    ) -> None:
        project_cards = load_cards(project_cards_dir(project.id))
        arc_card = project_cards.get("l3")
        show_card = project_cards.get("l4")

        l2_cards: list[dict] = []
        episodes: list[dict] = []
        for video in videos:
            cards = load_cards(self._cards_dir(video.id))
            l2 = cards.get("l2")
            if isinstance(l2, dict):
                l2_cards.append(l2)
            elif isinstance(l2, list):
                l2_cards.extend(item for item in l2 if isinstance(item, dict))

            info = self._load_episode_info(video.id)
            l1 = cards.get("l1")
            episodes.append(
                {
                    "video_id": video.id,
                    "ep": video.ep_no if video.ep_no is not None else info.get("ep") or 1,
                    "title": video.title,
                    "subtitle_sources": info.get("subtitle_sources") or [],
                    "coverage_level": info.get("coverage_level"),
                    "asr_pending_review": bool(info.get("asr_pending_review")),
                    "asr_missing": bool(info.get("asr_missing")),
                    "l1_observed": isinstance(l1, dict) and bool(l1.get("cards")),
                }
            )
        if not l2_cards:
            raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

        meta = self._project_report_meta(project, episodes)
        template = ensure_default_template(db)
        report = render_project_report(
            project,
            episodes,
            l2_cards,
            arc_card,
            show_card,
            meta,
            template_text=template.render_template or DEFAULT_REPORT_TEMPLATE,
        )
        if not self._update(db, task_id, stage="rendering", progress=PROGRESS_RENDER):
            return

        cards: dict = {"l2": l2_cards}
        if isinstance(arc_card, dict):
            cards["l3"] = arc_card
        if isinstance(show_card, dict):
            cards["l4"] = show_card
        build_show(project, cards, report, db, project_id=project.id)

    # ---------- 状态与进度 ----------

    def _update(
        self,
        db: Session,
        task_id: int,
        *,
        stage=_UNSET,
        progress=_UNSET,
        status=_UNSET,
        error=_UNSET,
    ) -> bool:
        """条件更新任务行；返回 False 表示任务已被取消、本次写入被拒绝。"""
        values: dict[str, object] = {"updated_at": func.now()}
        if stage is not _UNSET:
            values["stage"] = stage
        if progress is not _UNSET:
            values["progress"] = max(0, min(100, int(progress)))
        if status is not _UNSET:
            values["status"] = status
        if error is not _UNSET:
            values["error"] = error

        result = db.execute(
            update(Task)
            .where(Task.id == task_id, Task.status != "canceled")
            .values(**values)
        )
        db.commit()
        return result.rowcount > 0

    def _is_canceled(self, db: Session, task_id: int) -> bool:
        # 用标量查询而不是身份映射里的对象，确保看到其他会话刚写入的取消状态
        status = db.execute(
            select(Task.status).where(Task.id == task_id)
        ).scalar_one_or_none()
        return status == "canceled"

    def _handle_failure(
        self, db: Session, task_id: int, stage: str, exc: Exception
    ) -> None:
        if isinstance(exc, ConfigurationError):
            message = "请先在设置页配置模型服务"
        else:
            label = _STAGE_NAMES.get(stage, "拆解")
            detail = str(exc).strip() or exc.__class__.__name__
            message = f"{label}失败：{detail}"
        try:
            self._update(
                db,
                task_id,
                stage="failed",
                status="failed",
                error=message[:2000],
            )
        except Exception:  # noqa: BLE001 落库失败只记录，不能反过来打死 Worker
            logger.exception("任务 %s 失败状态写入数据库失败", task_id)

    # ---------- 产物路径 ----------

    def _episodes_path(self, video_id: int) -> Path:
        return settings.data_dir / "work" / str(video_id) / "episodes.json"

    def _cards_dir(self, video_id: int) -> Path:
        return settings.data_dir / "work" / str(video_id) / "cards"

    def _preprocess_ready(self, video: Video) -> bool:
        # 只信状态不够：产物可能被手工清理；两者都在才算可跳过。
        return video.status == "preprocessed" and self._episodes_path(video.id).is_file()

    def _analysis_ready(self, video_id: int) -> bool:
        return (self._cards_dir(video_id) / "l2.json").is_file()

    def _analysis_progress(self, video_id: int, started_at: float) -> int:
        # 用 mtime 过滤上一轮遗留卡片：analyze_video 开始时会先清空 cards/，
        # 在清空完成前不能把旧文件当成新进度。
        progress = PROGRESS_PREPROCESS
        for filename, value in _ANALYSIS_STEPS:
            path = self._cards_dir(video_id) / filename
            try:
                if path.is_file() and path.stat().st_mtime >= started_at - 1:
                    progress = max(progress, value)
            except OSError:
                continue
        return progress

    def _project_analysis_ready(self, project_id: int, videos: list[Video]) -> bool:
        # 集卡与项目级 L3/L4 全部在盘上才算完成，否则续跑聚合
        cards_dir = project_cards_dir(project_id)
        return (
            bool(videos)
            and all(self._analysis_ready(video.id) for video in videos)
            and (cards_dir / "l3.json").is_file()
            and (cards_dir / "l4.json").is_file()
        )

    def _project_analysis_progress(self, project_id: int, video_ids: list[int]) -> int:
        progress = PROGRESS_PREPROCESS
        if video_ids:
            completed = sum(
                1 for video_id in video_ids if self._analysis_ready(video_id)
            )
            span = PROJECT_EPISODE_PROGRESS_END - PROGRESS_PREPROCESS
            progress += int(span * completed / len(video_ids))
        cards_dir = project_cards_dir(project_id)
        if (cards_dir / "l3.json").is_file():
            progress = max(progress, PROJECT_EPISODE_PROGRESS_END + 2)
        if (cards_dir / "l4.json").is_file():
            progress = max(progress, PROGRESS_ANALYZE)
        return progress

    def _project_report_meta(self, project: Project, episodes: list[dict]) -> dict:
        sources: list[str] = []
        for episode in episodes:
            for source in episode.get("subtitle_sources") or []:
                source = str(source).strip()
                if source and source not in sources:
                    sources.append(source)
        return {
            "title": str(project.title or ""),
            "ep_count": len(episodes),
            "total_episodes": len(episodes),
            "subtitle_sources": sources,
            "asr_pending_review": any(
                bool(episode.get("asr_pending_review")) for episode in episodes
            ),
            # 只有所有集都缺 ASR 时才写「ASR 未产出」，避免掩盖部分集可用
            "asr_missing": bool(episodes)
            and all(bool(episode.get("asr_missing")) for episode in episodes),
            "frame_observed": any(
                bool(episode.get("l1_observed")) for episode in episodes
            ),
        }

    def _load_episode_info(self, video_id: int) -> dict:
        path = self._episodes_path(video_id)
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def _report_meta(self, video: Video, episode: dict) -> dict:
        meta = dict(video.meta_json) if isinstance(video.meta_json, dict) else {}
        meta["title"] = str(video.title or meta.get("title") or "").strip()
        meta["duration_s"] = video.duration_s
        if episode:
            meta["subtitle_sources"] = episode.get("subtitle_sources") or []
            meta["coverage_level"] = episode.get("coverage_level")
            meta["asr_pending_review"] = bool(episode.get("asr_pending_review"))
            meta["ep"] = episode.get("ep")
        return meta

    def _partial(self, cards: dict) -> bool:
        for layer in ("l4", "l3"):
            payload = cards.get(layer)
            if isinstance(payload, dict) and isinstance(payload.get("partial"), bool):
                return payload["partial"]
        return True


_worker: TaskWorker | None = None
_worker_guard = threading.Lock()


def get_worker() -> TaskWorker:
    """进程内单例；API 用它唤醒，lifespan 用它启停。"""
    global _worker
    with _worker_guard:
        if _worker is None:
            _worker = TaskWorker()
        return _worker


def start_worker() -> TaskWorker:
    worker = get_worker()
    worker.start()
    return worker


def stop_worker() -> None:
    worker = _worker
    if worker is not None:
        worker.stop()
