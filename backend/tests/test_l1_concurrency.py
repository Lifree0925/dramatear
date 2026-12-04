"""L1 场景级并发：保序、失败隔离、首场景语义与并发度回退。"""

from __future__ import annotations

import re
import sys
import threading
import time
from pathlib import Path

import pytest

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.core.config import settings
from app.pipeline.p2_analyze import l1_scene
from app.pipeline.p2_analyze._llm import CardValidationError
from app.pipeline.p2_analyze.provider import ProviderError
from app.pipeline.p2_analyze.schemas import EvidenceRef, SceneCard

_SCENE_RE = re.compile(r"场景：(EP\d+-S\d+)")
_SCENE_SLEEP_SECONDS = 0.3


def _frame_name(index: int) -> str:
    return f"ep1_s{index}_0.jpg"


def _scene(index: int) -> dict:
    return {
        "id": f"EP1-S{index}",
        "start": float(index * 4),
        "end": float(index * 4 + 4),
        "subtitle": [],
        "asr_text": "",
        "frames": [_frame_name(index)],
    }


def _episode(count: int) -> dict:
    return {
        "ep": 1,
        "duration": float(count * 4),
        "coverage": 0.3,
        "coverage_level": "low",
        "subtitle_sources": [],
        "asr_pending_review": False,
        "low_subtitle": True,
        "scenes": [_scene(index) for index in range(1, count + 1)],
    }


def _write_frames(frames_dir: Path, indices: list[int]) -> None:
    for index in indices:
        (frames_dir / _frame_name(index)).write_bytes(b"fake-jpeg")


def _scene_card(scene_id: str) -> SceneCard:
    index = int(scene_id.rsplit("S", 1)[1])
    return SceneCard(
        scene_id=scene_id,
        shot_type="中景",
        evidence=EvidenceRef(
            ep=1,
            t=(float(index * 4), float(index * 4 + 4)),
            frames=[_frame_name(index)],
        ),
    )


def _scene_id_from(messages: list[dict]) -> str:
    for part in messages[-1]["content"]:
        if part.get("type") == "text":
            match = _SCENE_RE.search(part["text"])
            if match:
                return match.group(1)
    raise AssertionError("L1 消息中未找到场景 ID")


class _MockSceneClient:
    """按场景 ID 返回卡片或抛错，并记录同时在跑的调用数。"""

    def __init__(
        self,
        *,
        delays: dict[str, float] | None = None,
        failures: dict[str, Exception] | None = None,
    ) -> None:
        self.delays = delays or {}
        self.failures = failures or {}
        self.finished: list[str] = []
        self.peak = 0
        self._active = 0
        self._lock = threading.Lock()

    def chat_json(self, messages, model, temperature=0.0):
        scene_id = _scene_id_from(messages)
        with self._lock:
            self._active += 1
            self.peak = max(self.peak, self._active)
        try:
            time.sleep(self.delays.get(scene_id, 0.0))
            failure = self.failures.get(scene_id)
            if failure is not None:
                raise failure
            return _scene_card(scene_id)
        finally:
            with self._lock:
                self._active -= 1
                self.finished.append(scene_id)


def _run(monkeypatch, tmp_path: Path, episode: dict, client, concurrency: int):
    monkeypatch.setattr(settings, "l1_concurrency", concurrency)
    return l1_scene.run_l1(
        episode,
        client=client,
        video_id=7,
        frames_dir=tmp_path,
    )


def test_run_l1_preserves_order_when_calls_finish_out_of_order(
    monkeypatch, tmp_path: Path
) -> None:
    _write_frames(tmp_path, [1, 2, 3, 4])
    # 越靠前的场景越慢，保证完成顺序与输入顺序相反
    client = _MockSceneClient(
        delays={"EP1-S1": 0.24, "EP1-S2": 0.16, "EP1-S3": 0.08}
    )

    outcome = _run(monkeypatch, tmp_path, _episode(4), client, concurrency=4)

    assert outcome.skipped is False
    assert [card.scene_id for card in outcome.cards] == [
        "EP1-S1",
        "EP1-S2",
        "EP1-S3",
        "EP1-S4",
    ]
    # 先证明完成顺序确实被打乱，否则这条测试没有覆盖到保序逻辑
    assert client.finished[0] == "EP1-S4"
    assert client.finished[-1] == "EP1-S1"


@pytest.mark.parametrize(
    "failure",
    [
        ProviderError("模型服务返回 HTTP 400：image unsupported"),
        CardValidationError("EP1-S2 场景卡 输出校验失败（已重试 1 次）"),
    ],
)
def test_run_l1_skips_failed_scene_and_keeps_others(
    monkeypatch, tmp_path: Path, failure: Exception
) -> None:
    _write_frames(tmp_path, [1, 2, 3, 4])
    client = _MockSceneClient(failures={"EP1-S2": failure})

    outcome = _run(monkeypatch, tmp_path, _episode(4), client, concurrency=4)

    assert outcome.skipped is False
    assert [card.scene_id for card in outcome.cards] == ["EP1-S1", "EP1-S3", "EP1-S4"]
    assert any("EP1-S2 L1 失败已跳过" in warning for warning in outcome.warnings)


def test_run_l1_first_scene_failure_skips_whole_episode(
    monkeypatch, tmp_path: Path
) -> None:
    _write_frames(tmp_path, [1, 2, 3])
    # 首场景失败、后续场景成功：串行版在首卡失败时整体跳过，并发版必须等价
    client = _MockSceneClient(
        failures={"EP1-S1": ProviderError("model does not support image_url")}
    )

    outcome = _run(monkeypatch, tmp_path, _episode(3), client, concurrency=3)

    assert outcome.skipped is True
    assert outcome.cards == []
    assert "视觉模型不可用" in outcome.reason


def test_run_l1_all_scenes_failure_skips_whole_episode(
    monkeypatch, tmp_path: Path
) -> None:
    _write_frames(tmp_path, [1, 2, 3])
    client = _MockSceneClient(
        failures={f"EP1-S{index}": ProviderError("boom") for index in range(1, 4)}
    )

    outcome = _run(monkeypatch, tmp_path, _episode(3), client, concurrency=3)

    assert outcome.skipped is True
    assert outcome.cards == []
    assert "视觉模型不可用" in outcome.reason


def test_run_l1_scenes_actually_run_concurrently(
    monkeypatch, tmp_path: Path
) -> None:
    scene_count = 8
    _write_frames(tmp_path, list(range(1, scene_count + 1)))
    client = _MockSceneClient(
        delays={
            f"EP1-S{index}": _SCENE_SLEEP_SECONDS
            for index in range(1, scene_count + 1)
        }
    )

    started = time.monotonic()
    outcome = _run(
        monkeypatch, tmp_path, _episode(scene_count), client, concurrency=4
    )
    elapsed = time.monotonic() - started

    serial_estimate = scene_count * _SCENE_SLEEP_SECONDS
    assert len(outcome.cards) == scene_count
    assert client.peak >= 2
    assert elapsed < serial_estimate / 2


@pytest.mark.parametrize("concurrency", [0, -3])
def test_run_l1_non_positive_concurrency_falls_back_to_serial(
    monkeypatch, tmp_path: Path, concurrency: int
) -> None:
    _write_frames(tmp_path, [1, 2, 3])
    client = _MockSceneClient(
        delays={f"EP1-S{index}": 0.05 for index in range(1, 4)}
    )

    outcome = _run(monkeypatch, tmp_path, _episode(3), client, concurrency=concurrency)

    assert client.peak == 1
    assert outcome.skipped is False
    assert [card.scene_id for card in outcome.cards] == ["EP1-S1", "EP1-S2", "EP1-S3"]


def test_run_l1_single_scene_does_not_start_thread_pool(
    monkeypatch, tmp_path: Path
) -> None:
    _write_frames(tmp_path, [1])
    client = _MockSceneClient()

    outcome = _run(monkeypatch, tmp_path, _episode(1), client, concurrency=4)

    assert client.peak == 1
    assert [card.scene_id for card in outcome.cards] == ["EP1-S1"]


def test_run_l1_missing_frames_warning_keeps_other_scenes(
    monkeypatch, tmp_path: Path
) -> None:
    _write_frames(tmp_path, [1, 3])
    episode = _episode(3)
    episode["scenes"][1]["frames"] = ["missing.jpg"]
    client = _MockSceneClient()

    outcome = _run(monkeypatch, tmp_path, episode, client, concurrency=3)

    assert outcome.skipped is False
    assert [card.scene_id for card in outcome.cards] == ["EP1-S1", "EP1-S3"]
    assert any("EP1-S2 缺少帧文件" in warning for warning in outcome.warnings)
    assert any("EP1-S2 无可用帧" in warning for warning in outcome.warnings)
