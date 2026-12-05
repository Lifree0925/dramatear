"""L1 视觉模型实测对比：同一视频的前 N 个场景分别用多个模型跑场景卡。

用法（在 backend 目录）：
  .venv/bin/python scripts/bench_l1.py --video-id 1 --models glm-4.5v,glm-4v-flash --scenes 6

Base URL 与 API Key 默认从 settings 表读取（与拆解任务同源，Key 不落日志）；
--base-url/--api-key 可覆盖（供临时对比三方中转）。只读数据、不发任务、不写库。
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.core.config import settings
from app.llm.client import LLMClient
from app.llm.errors import ProviderError
from app.llm.resolve import EndpointConfig
from app.models.settings import ModelSettings
from app.pipeline.p2_analyze._llm import CardValidationError, chat_card
from app.pipeline.p2_analyze.char_anchors import load_cached_anchors
from app.pipeline.p2_analyze.l1_scene import (
    _select_l1_frame_names,
    load_scene_frames,
    merge_anchor_libraries,
)
from app.pipeline.p2_analyze.prompts import build_l1_messages
from app.pipeline.p2_analyze.schemas import SceneCard


def _load_episode(video_id: int) -> dict:
    path = settings.data_dir / "work" / str(video_id) / "episodes.json"
    with open(path, encoding="utf-8") as handle:
        return __import__("json").load(handle)


def _endpoint(api_key: str | None, base_url: str | None) -> tuple[str, str]:
    engine = create_engine(settings.database_url)
    with Session(engine) as db:
        row = db.get(ModelSettings, 1)
        key = api_key if api_key is not None else (row.default_api_key if row else "")
        url = base_url if base_url is not None else (row.default_base_url if row else "")
    return url or "", key or ""


def _bench_model(
    model: str,
    scenes: list[dict],
    frames_dir: Path,
    client: LLMClient,
    anchors: list[dict],
    anchor_frames: list[tuple[str, str]],
) -> dict:
    """串行逐场景跑 L1，返回逐场景明细与汇总（与真实任务的 prepare 同源）。"""

    rows: list[dict] = []
    started = time.monotonic()
    for scene in scenes:
        scene_id = str(scene.get("id") or "?")
        frames, missing = load_scene_frames(
            scene, frames_dir, frame_names=_select_l1_frame_names(scene)
        )
        if not frames:
            rows.append({"scene": scene_id, "ok": False, "error": f"无可用帧{missing}"})
            continue
        messages = build_l1_messages(
            scene,
            frames,
            ep=1,
            anchors=anchors or None,
            anchor_frames=anchor_frames or None,
        )
        begin = time.monotonic()
        try:
            card = chat_card(client, messages, SceneCard, context=f"{scene_id} 场景卡")
            rows.append(
                {
                    "scene": scene_id,
                    "ok": True,
                    "latency_s": round(time.monotonic() - begin, 1),
                    "out_chars": len(card.model_dump_json()),
                }
            )
        except (CardValidationError, ProviderError, Exception) as exc:
            rows.append(
                {
                    "scene": scene_id,
                    "ok": False,
                    "latency_s": round(time.monotonic() - begin, 1),
                    "error": f"{type(exc).__name__}: {str(exc)[:160]}",
                }
            )
    total = time.monotonic() - started
    oks = [row for row in rows if row["ok"]]
    return {
        "model": model,
        "scenes": len(rows),
        "ok": len(oks),
        "failed": len(rows) - len(oks),
        "total_s": round(total, 1),
        "avg_latency_s": round(sum(row["latency_s"] for row in rows) / len(rows), 1) if rows else 0,
        "avg_out_chars": (
            round(sum(row["out_chars"] for row in oks) / len(oks)) if oks else 0
        ),
        "rows": rows,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--video-id", type=int, required=True, help="work 目录下的视频 id")
    parser.add_argument("--models", required=True, help="逗号分隔的模型名，如 glm-4.5v,glm-4v-flash")
    parser.add_argument("--scenes", type=int, default=6, help="最多测前 N 个场景")
    parser.add_argument("--base-url", default=None, help="覆盖 settings 里的 Base URL")
    parser.add_argument("--api-key", default=None, help="覆盖 settings 里的 API Key（不回显）")
    args = parser.parse_args()

    episode = _load_episode(args.video_id)
    scenes = [scene for scene in episode.get("scenes") or [] if isinstance(scene, dict)]
    scenes = scenes[: max(1, args.scenes)]
    frames_dir = settings.data_dir / "work" / str(args.video_id) / "frames"
    base_url, api_key = _endpoint(args.api_key, args.base_url)

    anchors = load_cached_anchors(args.video_id) or []
    l1_anchors = merge_anchor_libraries(anchors, None)
    anchor_frames: list[tuple[str, str]] = []
    for anchor in l1_anchors:
        ref = Path(str(anchor.get("ref_frame") or "")).name
        path = frames_dir / ref
        if ref and path.is_file():
            from app.pipeline.p2_analyze.l1_scene import _image_data_url

            anchor_frames.append((ref, _image_data_url(path.read_bytes(), path.suffix)))

    print(f"视频 id={args.video_id} 场景数={len(scenes)} BaseURL={base_url or '(空)'}")
    for model_name in [name.strip() for name in args.models.split(",") if name.strip()]:
        client = LLMClient(EndpointConfig(base_url, api_key, model_name))
        result = _bench_model(model_name, scenes, frames_dir, client, l1_anchors, anchor_frames)
        print(
            f"\n[{result['model']}] 成功 {result['ok']}/{result['scenes']} "
            f"总时长 {result['total_s']}s 平均 {result['avg_latency_s']}s/场景 "
            f"平均输出 {result['avg_out_chars']} 字符"
        )
        for row in result["rows"]:
            status = f"ok {row.get('latency_s')}s" if row["ok"] else f"FAIL {row.get('error')}"
            print(f"  {row['scene']}: {status}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
