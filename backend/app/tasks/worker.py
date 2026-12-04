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
from sqlalchemy.orm.attributes import set_committed_value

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
from app.tasks.progress_reporter import ProgressReporter
from app.tasks.review_gate import ReviewAborted, ReviewGate
from app.tasks.snapshot import SnapshotSettingsSession

logger = logging.getLogger(__name__)


class TaskStageError(RuntimeError):
    """任务阶段质量门失败：消息面向用户，由 _handle_failure 直接落库。"""

ACTIVE_STATUSES = ("pending", "running", "retrying")
TERMINAL_STAGES = ("done", "failed", "canceled")

PROGRESS_PREPROCESS = 40
PROGRESS_ANALYZE = 85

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
        # 启动时先把上次停在等待确认的任务送回队列：进程退出后闸门内存状态
        # 已丢失，无法原地恢复等待，只能重跑；断点续跑会跳过已完成层。
        self._requeue_waiting()
        while not self._stop.is_set():
            try:
                worked = self.run_once()
            except Exception:  # noqa: BLE001 Worker 线程不能因单次异常退出
                logger.exception("任务 Worker 循环异常")
                worked = False
            if not worked:
                self._wake.wait(self._poll_interval)
                self._wake.clear()

    def _requeue_waiting(self) -> None:
        """把重启前停在等待确认的任务重新排队；只在 Worker 主循环启动时调用。"""
        try:
            with self._session_factory() as db:
                db.execute(
                    update(Task)
                    .where(Task.status == "waiting", Task.stage == "awaiting_review")
                    .values(status="pending", updated_at=func.now())
                )
                db.commit()
        except Exception:  # noqa: BLE001 恢复失败不能阻止 Worker 启动
            logger.exception("等待确认任务重新入队失败")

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
            review_notes = self._apply_review_rejections(db, task)
            # 预处理：状态已标记且产物在盘上才算完成；asr_missing 的降级产物同样接受
            if not self._preprocess_ready(video):
                detail = {"phase": "preprocessing", "message": "预处理中"}
                if not self._update(
                    db,
                    task_id,
                    stage="preprocessing",
                    progress=progress,
                    progress_detail=detail,
                ):
                    return
                stage = "preprocessing"
                self._run_preprocess(db, video, task_id=task_id, detail=detail)
                progress = max(progress, PROGRESS_PREPROCESS)
                if not self._update(
                    db,
                    task_id,
                    stage="preprocessing",
                    progress=progress,
                    progress_detail={"phase": "preprocessing", "message": "预处理完成"},
                ):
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
                outcome = self._run_analysis(
                    db, task_id, video, snapshot, review_notes=review_notes
                )
                if outcome != "done":
                    return
                progress = max(progress, PROGRESS_ANALYZE)
                if not self._update(
                    db,
                    task_id,
                    stage="analyzing",
                    progress=progress,
                    progress_detail={"phase": "analyzing", "message": "拆解完成"},
                ):
                    return
                if not self._analysis_ready(video.id):
                    raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

            if self._is_canceled(db, task_id):
                return

            stage = "awaiting_report_review"
            self._await_report_review(db, task, progress)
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
            review_notes = self._apply_review_rejections(db, task)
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
                detail = {
                    "phase": "preprocessing",
                    "message": f"预处理 Ep {index}/{len(videos)}",
                    "ep": index,
                    "ep_total": len(videos),
                }
                if not self._update(db, task_id, progress_detail=detail):
                    return
                if not self._preprocess_ready(video):
                    self._run_preprocess(db, video, task_id=task_id, detail=detail)
                progress = max(progress, int(PROGRESS_PREPROCESS * index / len(videos)))
                if not self._update(
                    db,
                    task_id,
                    stage="preprocessing",
                    progress=progress,
                    progress_detail=detail,
                ):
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
                    db, task_id, project, videos, snapshot, review_notes=review_notes
                )
                if outcome != "done":
                    return
                progress = max(progress, PROGRESS_ANALYZE)
                if not self._update(
                    db,
                    task_id,
                    stage="analyzing",
                    progress=progress,
                    progress_detail={"phase": "analyzing", "message": "拆解完成"},
                ):
                    return
                if not self._project_analysis_ready(project.id, videos):
                    raise RuntimeError("拆解未产出可用卡片，请检查模型服务后重试")

            if self._is_canceled(db, task_id):
                return

            stage = "awaiting_report_review"
            self._await_report_review(db, task, progress)
        except Exception as exc:  # noqa: BLE001 单任务失败必须落库而不是打死 Worker
            logger.exception("项目拆解任务 %s 在 %s 阶段失败", task_id, stage)
            project.status = "ready"
            db.commit()
            self._handle_failure(db, task_id, stage, exc)

    @staticmethod
    def _discard(*paths: Path) -> None:
        for path in paths:
            # 打回只清理需要重算的产物；不存在说明本来就待重建。
            path.unlink(missing_ok=True)

    def _apply_review_rejections(self, db: Session, task: Task) -> dict[int, list[dict]]:
        """打回后由 Worker 清理受影响产物，让断点续跑重新生成这些层。

        清理必须发生在任务被领取之后，避免 API 线程与正在跑的 Worker
        同时读写产物；清理成功才清空审核材料，失败重试仍能凭 rejected 重做。
        返回按视频分组的修改意见，供 L1 重跑时作为提示词注入。
        """
        review = task.review_json if isinstance(task.review_json, dict) else {}
        rejected = review.get("rejected") if isinstance(review.get("rejected"), list) else []
        # 意见要在清理前读取，并保留到重新送审成功：进程重启后 Worker
        # 重新领取任务时，review_json 已清空但 repair_json 仍在，意见不会丢。
        repair = task.repair_json if isinstance(task.repair_json, dict) else {}
        review_notes: dict[int, list[dict]] = {}
        for entry in repair.get("notes") or []:
            if not isinstance(entry, dict):
                continue
            note = str(entry.get("reason") or "").strip()
            try:
                video_id = int(entry.get("video_id"))
            except (TypeError, ValueError):
                continue
            if not note:
                continue
            review_notes.setdefault(video_id, []).append(
                {"scene_id": entry.get("scene_id"), "note": note}
            )
        if not rejected and not review_notes:
            return {}
        work = settings.data_dir / "work"
        project_cards = (
            work / f"project_{task.project_id}" / "cards" if task.project_id else None
        )
        for entry in rejected:
            if not isinstance(entry, dict):
                continue
            layer = entry.get("layer")
            video_id = entry.get("video_id")
            cards = work / str(video_id) / "cards" if video_id is not None else None
            if layer == "L1" and cards is not None:
                # 场景卡是整集拆解的顶点，L1 作废后 L2 及项目聚合层都要重跑。
                self._discard(cards / "l1.json", cards / "l2.json")
                if project_cards is not None:
                    self._discard(project_cards / "l3.json", project_cards / "l4.json")
                else:
                    self._discard(cards / "l3.json", cards / "l4.json")
            elif layer == "L2" and cards is not None:
                self._discard(cards / "l2.json")
                if project_cards is not None:
                    self._discard(project_cards / "l3.json", project_cards / "l4.json")
            elif layer == "L3" and project_cards is not None:
                self._discard(project_cards / "l3.json", project_cards / "l4.json")
            elif layer == "L4" and project_cards is not None:
                self._discard(project_cards / "l4.json")
        if rejected:
            task.review_json = None
        # repair_json 暂不清理，等任务重新送审成功后由 _await_report_review 清空
        db.commit()
        return review_notes

    def _run_preprocess(
        self,
        db: Session,
        video: Video,
        *,
        task_id: int | None = None,
        detail: dict | None = None,
    ) -> None:
        # 预处理可能跑几分钟（下载/ASR），先写明细让任务中心不至于长时间停在旧文案
        if task_id is not None and detail is not None:
            self._update(db, task_id, progress_detail=detail)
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
        if task_id is not None and detail is not None:
            self._update(db, task_id, progress_detail=detail)

    def _run_analysis(
        self,
        db: Session,
        task_id: int,
        video: Video,
        snapshot: dict,
        review_notes: dict[int, list[dict]] | None = None,
    ) -> str:
        """跑 analyze_video，同时轮询明细、锚点确认与取消状态。

        分析必须在独立线程：主线程要持续取快照写库，并在等待确认时响应
        continue/cancel。主线程不杀分析线程，取消后仍等当前模型调用结束。
        analyze_video 的 db 参数只用快照伪 Session，真正的数据库会话留在
        Worker 线程，避免跨线程使用 Session。
        review_notes 是打回意见（video_id -> [{scene_id, note}]），只取本集。
        """
        outcome: dict[str, object] = {}
        reporter = ProgressReporter()
        gate = ReviewGate()
        notes = (review_notes or {}).get(video.id)

        def _target() -> None:
            try:
                outcome["summary"] = analyze_video(
                    video,
                    SnapshotSettingsSession(snapshot),
                    progress=reporter.report,
                    review_gate=gate,
                    review_notes=notes,
                )
            except ReviewAborted as exc:
                outcome["aborted"] = exc
            except Exception as exc:  # noqa: BLE001 线程内异常必须带回主线程落库
                outcome["error"] = exc

        thread = threading.Thread(
            target=_target, name=f"dramatear-analyze-{task_id}", daemon=True
        )
        started_at = time.time()
        thread.start()
        last_progress = PROGRESS_PREPROCESS
        last_detail: dict | None = None
        waiting = False

        while thread.is_alive():
            if self._stop.is_set():
                # 进程正在退出：任务保持 running，下次启动从阶段产物续跑；
                # 释放可能阻塞在锚点确认的 P2 线程，避免重启后残留等待线程
                gate.abort()
                logger.info("Worker 停止中，任务 %s 的分析保持 running", task_id)
                return "stopped"
            if self._is_canceled(db, task_id):
                # 模型调用不可中断，先唤醒可能阻塞在锚点确认的 P2 线程再等它结束
                gate.abort()
                thread.join()
                return "canceled"

            # 文件级进度仍按卡片落盘推进，明细只负责解释当前在做什么
            layer_progress = self._analysis_progress(video.id, started_at)
            if layer_progress > last_progress:
                last_progress = layer_progress
                if not self._update(
                    db, task_id, stage="analyzing", progress=layer_progress
                ):
                    gate.abort()
                    thread.join()
                    return "canceled"

            detail = reporter.snapshot()
            if detail is not None and detail != last_detail:
                if not self._update(db, task_id, progress_detail=detail):
                    gate.abort()
                    thread.join()
                    return "canceled"
                last_detail = detail

            payload = gate.snapshot()
            if payload is not None and not waiting:
                # 首次看到确认负载：落库为 waiting，前端据此展示锚点并等待用户操作
                waiting = True
                published = self._update(
                    db,
                    task_id,
                    stage="awaiting_review",
                    status="waiting",
                    progress_detail={**payload, "phase": "anchors"},
                )
                if not published:
                    gate.abort()
                    thread.join()
                    return "canceled"
            elif waiting:
                # 用标量查询而不是身份映射：continue/cancel 来自其他会话
                status = self._task_status(db, task_id)
                if status == "canceled":
                    gate.abort()
                    thread.join()
                    return "canceled"
                if status == "running":
                    gate.resume()
                    waiting = False
            thread.join(0.3)

        thread.join()
        if isinstance(outcome.get("aborted"), ReviewAborted):
            return "canceled"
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

    def _run_project_analysis(
        self,
        db: Session,
        task_id: int,
        project: Project,
        videos: list[Video],
        snapshot: dict,
        review_notes: dict[int, list[dict]] | None = None,
    ) -> str:
        """跑 analyze_project，并按集卡/聚合文件出现情况更新子进度。

        与单集路径一样放独立线程以轮询明细和锚点确认；分析线程内新建数据库
        会话读取项目视频，模型配置仍由快照伪 Session 隔离。
        """

        outcome: dict[str, object] = {}
        reporter = ProgressReporter()
        gate = ReviewGate()

        def _target() -> None:
            try:
                with self._session_factory() as analysis_db:
                    outcome["summary"] = analyze_project(
                        project,
                        analysis_db,
                        SnapshotSettingsSession(snapshot),
                        progress=reporter.report,
                        review_gate=gate,
                        review_notes=review_notes,
                    )
            except ReviewAborted as exc:
                outcome["aborted"] = exc
            except Exception as exc:  # noqa: BLE001 线程内异常必须带回主线程落库
                outcome["error"] = exc

        thread = threading.Thread(
            target=_target, name=f"dramatear-analyze-project-{task_id}", daemon=True
        )
        thread.start()
        last_progress = PROGRESS_PREPROCESS
        last_detail: dict | None = None
        waiting = False

        while thread.is_alive():
            if self._stop.is_set():
                gate.abort()
                logger.info("Worker 停止中，项目任务 %s 的分析保持 running", task_id)
                return "stopped"
            if self._is_canceled(db, task_id):
                gate.abort()
                thread.join()
                return "canceled"

            layer_progress = self._project_analysis_progress(project.id, videos)
            if layer_progress > last_progress:
                last_progress = layer_progress
                if not self._update(
                    db, task_id, stage="analyzing", progress=layer_progress
                ):
                    gate.abort()
                    thread.join()
                    return "canceled"

            detail = reporter.snapshot()
            if detail is not None and detail != last_detail:
                if not self._update(db, task_id, progress_detail=detail):
                    gate.abort()
                    thread.join()
                    return "canceled"
                last_detail = detail

            payload = gate.snapshot()
            if payload is not None and not waiting:
                waiting = True
                published = self._update(
                    db,
                    task_id,
                    stage="awaiting_review",
                    status="waiting",
                    progress_detail={**payload, "phase": "anchors"},
                )
                if not published:
                    gate.abort()
                    thread.join()
                    return "canceled"
            elif waiting:
                status = self._task_status(db, task_id)
                if status == "canceled":
                    gate.abort()
                    thread.join()
                    return "canceled"
                if status == "running":
                    gate.resume()
                    waiting = False
            thread.join(0.3)

        thread.join()
        if isinstance(outcome.get("aborted"), ReviewAborted):
            return "canceled"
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

    def _await_report_review(self, db: Session, task: Task, progress: int) -> None:
        from app.services.task_review import prepare_review

        with db.no_autoflush:
            prepare_review(task, db)
            review = task.review_json
            set_committed_value(task, "review_json", review)
            db.execute(
                update(Task)
                .where(Task.id == task.id, Task.status == "running")
                .values(
                    stage="awaiting_report_review",
                    status="waiting",
                    progress=max(progress, PROGRESS_ANALYZE),
                    review_json=review,
                    # 修复意见已完成使命（新一轮审核材料已生成），此时才清空
                    repair_json={},
                    progress_detail_json={"phase": "awaiting_report_review", "message": "等待审核"},
                    updated_at=func.now(),
                )
            )
        db.commit()

    def _update(
        self,
        db: Session,
        task_id: int,
        *,
        stage=_UNSET,
        progress=_UNSET,
        status=_UNSET,
        error=_UNSET,
        progress_detail=_UNSET,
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
        if progress_detail is not _UNSET:
            values["progress_detail_json"] = progress_detail

        result = db.execute(
            update(Task)
            .where(Task.id == task_id, Task.status != "canceled")
            .values(**values)
        )
        db.commit()
        return result.rowcount > 0

    def _task_status(self, db: Session, task_id: int) -> str | None:
        # 用标量查询而不是身份映射里的对象，确保看到其他会话刚写入的状态
        return db.execute(
            select(Task.status).where(Task.id == task_id)
        ).scalar_one_or_none()

    def _is_canceled(self, db: Session, task_id: int) -> bool:
        return self._task_status(db, task_id) == "canceled"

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

    def _episode_analysis_ready(self, video: Video) -> bool:
        """项目口径：集卡存在且集号与项目 ep_no 一致才算完成。

        单集跑过的 EP1 卡片会被项目重跑覆盖，仅按文件存在判断会让进度虚高，
        并让项目任务误以为分析已完成而跳过重跑。
        """
        path = self._cards_dir(video.id) / "l2.json"
        if not path.is_file():
            return False
        if video.ep_no is None:
            return True
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return False
        return isinstance(payload, dict) and payload.get("ep") == video.ep_no

    def _episodes_aligned(self, video: Video) -> bool:
        """episodes.json 的集号与场景 ID 必须已按项目集号落盘。

        历史项目只在内存覆写集号，episodes.json 仍是 EP1；前端按 scene_id
        关联 L1 卡帧会落空。未对齐时让拆解阶段重跑一次（卡片齐全不调模型）。
        """

        if video.ep_no is None:
            return True
        info = self._load_episode_info(video.id)
        if not info:
            return True
        try:
            ep = int(info.get("ep"))
        except (TypeError, ValueError):
            return False
        if ep != video.ep_no:
            return False
        scenes = info.get("scenes")
        if not isinstance(scenes, list):
            return True
        return all(
            not isinstance(scene, dict)
            or scene.get("id") == f"EP{video.ep_no}-S{index}"
            for index, scene in enumerate(scenes, start=1)
        )

    def _project_analysis_ready(self, project_id: int, videos: list[Video]) -> bool:
        # 集卡与项目级 L3/L4 全部在盘上、episodes 集号已对齐才算完成
        cards_dir = project_cards_dir(project_id)
        return (
            bool(videos)
            and all(self._episode_analysis_ready(video) for video in videos)
            and all(self._episodes_aligned(video) for video in videos)
            and (cards_dir / "l3.json").is_file()
            and (cards_dir / "l4.json").is_file()
        )

    def _project_analysis_progress(self, project_id: int, videos: list[Video]) -> int:
        progress = PROGRESS_PREPROCESS
        if videos:
            completed = sum(
                1 for video in videos if self._episode_analysis_ready(video)
            )
            span = PROJECT_EPISODE_PROGRESS_END - PROGRESS_PREPROCESS
            progress += int(span * completed / len(videos))
        cards_dir = project_cards_dir(project_id)
        if (cards_dir / "l3.json").is_file():
            progress = max(progress, PROJECT_EPISODE_PROGRESS_END + 2)
        if (cards_dir / "l4.json").is_file():
            progress = max(progress, PROGRESS_ANALYZE)
        return progress

    def _load_episode_info(self, video_id: int) -> dict:
        path = self._episodes_path(video_id)
        if not path.is_file():
            return {}
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
        return payload if isinstance(payload, dict) else {}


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
