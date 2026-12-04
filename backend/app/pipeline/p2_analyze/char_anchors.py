"""角色锚点库：L1 之前从首场景帧提取跨场景复用的角色键与参照帧。

L1 的 who 在跨场景时容易随服装、角度变化漂移成不同描述性称呼（S8 golden
set 第一轮 85.7% 的错误源于此）。锚点库把「角色键 → 稳定特征 + 参照帧」
固化下来，让 L1 认人靠对照而不是记忆；构建失败只降级为无锚点，不阻断 L1。
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.config import settings
from app.pipeline.p2_analyze._llm import chat_card
from app.pipeline.p2_analyze.l1_scene import _image_data_url
from app.pipeline.p2_analyze.prompts import build_anchor_messages

logger = logging.getLogger(__name__)

ANCHOR_FILENAME = "char_anchors.json"
MAX_ANCHORS = 4
# 只取首场景时，首场景的背影/虚影会让整集锚点库缺角色；改为逐场景采样，
# 8 帧是覆盖度与单次多模态请求成本的折中上限。
MAX_SOURCE_FRAMES = 8
# 已知角色参照图会与本集输入帧同时进入一次多模态请求，角色数封顶 4
# 与固定 char_key 范围一致，避免图片总量失控。
MAX_KNOWN_FRAME_CHARS = 4
# 空数组是模型的「没看到主要角色」回答；首次为空再给一次机会，连续空
# 结果按失败处理并落空缓存（读取侧把空缓存当无缓存，下次仍会重建）。
MAX_ANCHOR_ATTEMPTS = 2
_CHAR_KEY_PATTERN = re.compile(r"^角色[A-D]$")


class AnchorBuildError(RuntimeError):
    """锚点库缺少可用输入；调用方应记录 warning 并按无锚点继续 L1。"""


class AnchorItem(BaseModel):
    """单个角色锚点；char_key 限定固定键，避免模型自由命名。"""

    model_config = ConfigDict(extra="forbid")

    char_key: str = Field(pattern=r"^角色[A-D]$", description="固定角色键，如「角色A」")
    desc: str = Field(min_length=1, description="跨帧稳定的可辨识特征")
    ref_frame: str = Field(min_length=1, description="最清晰的参照帧文件名")


class AnchorLibrary(BaseModel):
    """锚点提取结果。

    GLM 的 json_object 模式可能把要求顶层数组的输出包成 {"anchors": [...]}；
    两种外壳都接受，避免一次可用的提取因包装差异整单丢弃。
    """

    model_config = ConfigDict(extra="ignore")

    anchors: list[AnchorItem] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def _accept_top_level_list(cls, value: Any) -> Any:
        if isinstance(value, list):
            return {"anchors": value}
        return value


def anchor_path(video_id) -> Path:
    return settings.data_dir / "work" / str(video_id) / ANCHOR_FILENAME


def registry_path(project_id) -> Path:
    return settings.data_dir / "work" / f"project_{project_id}" / ANCHOR_FILENAME


def _write_anchors(path: Path, video_id, ep: int, anchors: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"video_id": video_id, "ep": ep, "anchors": anchors}
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temp_path, path)


def load_cached_anchors(video_id) -> list[dict] | None:
    """读取锚点缓存；文件不存在或损坏时返回 None 让调用方重建。"""

    path = anchor_path(video_id)
    if not path.is_file():
        return None
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("角色锚点缓存无法读取，将重新构建 %s：%s", path, exc)
        return None
    if isinstance(payload, list):
        raw_items = payload
    elif isinstance(payload, dict):
        raw_items = payload.get("anchors")
    else:
        return None
    if not isinstance(raw_items, list):
        return None
    try:
        items = [AnchorItem.model_validate(item) for item in raw_items]
    except (TypeError, ValueError):
        logger.warning("角色锚点缓存结构不合法，将重新构建 %s", path)
        return None
    if not items:
        # 旧版把空数组当合法结果落盘，导致后续分析永远跳过锚点提取；
        # 这里把空缓存视为「无缓存」，让本次重新调用模型。
        logger.info("角色锚点缓存为空，视为无缓存并重新构建 %s", path)
        return None
    return [item.model_dump(mode="json") for item in items]


def _project_id_from_registry_path(path: Path):
    """注册表路径形如 work/project_{id}/char_anchors.json，用于补全 project_id。"""

    name = path.parent.name
    prefix = "project_"
    if not name.startswith(prefix):
        return None
    raw = name[len(prefix) :]
    return int(raw) if raw.isdigit() else raw


def _valid_char_key(value: str) -> bool:
    return bool(_CHAR_KEY_PATTERN.fullmatch(value))


def _write_registry(path: Path, registry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_suffix(path.suffix + ".tmp")
    temp_path.write_text(
        json.dumps(registry, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    os.replace(temp_path, path)


def load_registry(registry_path: Path) -> dict:
    """读取项目级角色注册表；缺失或损坏时返回空表，不阻断项目拆解。"""

    path = Path(registry_path)
    project_id = _project_id_from_registry_path(path)
    empty = {"project_id": project_id, "characters": []}
    if not path.is_file():
        return empty
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("项目角色注册表无法读取，按空表处理 %s：%s", path, exc)
        return empty
    if not isinstance(payload, dict):
        logger.warning("项目角色注册表结构不合法，按空表处理 %s", path)
        return empty

    raw_project_id = payload.get("project_id")
    if raw_project_id is not None:
        project_id = raw_project_id
    characters: list[dict] = []
    raw_characters = payload.get("characters")
    if not isinstance(raw_characters, list):
        # 更早版本把角色列表存在 anchors 键下；两代格式都读，避免升级后
        # 项目角色键全部丢失。
        raw_characters = payload.get("anchors")
    if not isinstance(raw_characters, list):
        return {"project_id": project_id, "characters": []}
    for item in raw_characters:
        if not isinstance(item, dict):
            continue
        char_key = str(item.get("char_key") or "").strip()
        desc = str(item.get("desc") or "").strip()
        # 注册表可能来自旧版本或被手工编辑；键越界会让模型输出过不了
        # AnchorItem 校验，直接丢弃这些条目比整表失效更安全。
        if not _valid_char_key(char_key) or not desc:
            continue
        appearances: list[dict] = []
        for appearance in item.get("appearances") or []:
            if not isinstance(appearance, dict):
                continue
            video_id = appearance.get("video_id")
            ref_frame = str(appearance.get("ref_frame") or "").strip()
            # ep_no 只用于选最近参照帧，旧数据缺失时仍可用该 appearance；
            # 没有来源 video_id 或帧名则无法跨视频定位，跳过。
            if video_id is None or not ref_frame:
                continue
            appearances.append(
                {
                    "video_id": video_id,
                    "ep_no": appearance.get("ep_no"),
                    "ref_frame": ref_frame,
                }
            )
        if not appearances:
            # 旧版注册表把来源直接挂在角色条目上（无 appearances 列表）。
            legacy_video_id = item.get("video_id")
            legacy_ref_frame = str(item.get("ref_frame") or "").strip()
            if legacy_video_id is not None and legacy_ref_frame:
                appearances.append(
                    {
                        "video_id": legacy_video_id,
                        "ep_no": item.get("ep_no"),
                        "ref_frame": legacy_ref_frame,
                    }
                )
        characters.append(
            {"char_key": char_key, "desc": desc, "appearances": appearances}
        )
    return {"project_id": project_id, "characters": characters}


def load_known_characters(registry_path: Path) -> list[dict]:
    """取注册表中已有角色（含 appearances）注入锚点提取。

    appearances 不进入 prompt 文本，但 resolve_known_frames 要靠它定位
    最近一次参照帧；只返回 char_key/desc 会让跨集换装消歧失去图片依据。
    """

    registry = load_registry(registry_path)
    return [
        {
            "char_key": item["char_key"],
            "desc": item["desc"],
            "appearances": item["appearances"],
        }
        for item in registry["characters"]
    ]


def _latest_appearance(appearances: list[dict] | None) -> dict | None:
    """取注册表中集号最大的 appearance；集号缺失时按列表顺序兜底。"""

    latest: dict | None = None
    latest_rank: tuple[bool, int, int] | None = None
    for index, appearance in enumerate(appearances or []):
        if not isinstance(appearance, dict):
            continue
        video_id = appearance.get("video_id")
        ref_frame = Path(str(appearance.get("ref_frame") or "")).name
        if video_id is None or not ref_frame:
            continue
        try:
            ep_no = int(appearance.get("ep_no"))
        except (TypeError, ValueError):
            ep_no = None
        # 合法集号永远优先于缺失集号的条目，避免手工编辑的脏数据抢占参照图
        rank = (ep_no is not None, ep_no if ep_no is not None else -1, index)
        if latest_rank is None or rank > latest_rank:
            latest_rank = rank
            latest = {"video_id": video_id, "ref_frame": ref_frame}
    return latest


def resolve_known_frames(
    known_characters: list[dict] | None,
    *,
    max_chars: int = MAX_KNOWN_FRAME_CHARS,
) -> list[tuple[str, str, tuple[str, str] | None]]:
    """把已知角色解析为 (char_key, desc, (参照帧名, data URL))。

    只靠文本 desc 无法区分换装后的同一人物（项目 1 的 13/14 集男主穿冰球服/
    黑卫衣时被误配），所以把最近一次 appearance 的参照帧一并传给锚点提取。
    参照帧可能已被清理或手工改坏：此时保留纯文本条目而不是丢掉角色身份。
    """

    resolved: list[tuple[str, str, tuple[str, str] | None]] = []
    if max_chars <= 0:
        return resolved
    seen: set[str] = set()
    for item in known_characters or []:
        if not isinstance(item, dict):
            continue
        char_key = str(item.get("char_key") or "").strip()
        desc = str(item.get("desc") or "").strip()
        if not char_key or not desc or char_key in seen:
            continue
        seen.add(char_key)
        frame: tuple[str, str] | None = None
        latest = _latest_appearance(item.get("appearances"))
        if latest is not None:
            path = (
                settings.data_dir
                / "work"
                / str(latest["video_id"])
                / "frames"
                / latest["ref_frame"]
            )
            if path.is_file():
                try:
                    frame = (
                        latest["ref_frame"],
                        _image_data_url(path.read_bytes(), path.suffix),
                    )
                except OSError as exc:
                    logger.warning("读取已知角色参照帧失败 %s：%s", path, exc)
            else:
                logger.info(
                    "已知角色 %s 的参照帧不存在，按纯文本处理：%s", char_key, path
                )
        resolved.append((char_key, desc, frame))
        if len(resolved) >= max_chars:
            break
    return resolved


def known_character_anchors(known_characters: list[dict] | None) -> list[dict]:
    """把项目注册表角色转成 L1 锚点条目。

    每个角色取最近一次 appearance 的 video_id/ref_frame：参照帧可能属于
    别的视频目录，L1 读取时必须靠 ref_video_id 跨视频定位。旧注册表没有
    来源信息时只给文字锚点（ref_frame 为空），不阻断 L1 认人。
    """

    anchors: list[dict] = []
    seen: set[str] = set()
    for item in known_characters or []:
        if not isinstance(item, dict):
            continue
        char_key = str(item.get("char_key") or "").strip()
        desc = str(item.get("desc") or "").strip()
        if not _valid_char_key(char_key) or not desc or char_key in seen:
            continue
        seen.add(char_key)
        anchor: dict[str, Any] = {"char_key": char_key, "desc": desc, "ref_frame": ""}
        latest = _latest_appearance(item.get("appearances"))
        if latest is not None:
            anchor["ref_frame"] = latest["ref_frame"]
            anchor["ref_video_id"] = latest["video_id"]
        anchors.append(anchor)
        if len(anchors) >= MAX_ANCHORS:
            break
    return anchors


def merge_anchor_libraries(
    episode_anchors: list[dict] | None,
    known_characters: list[dict] | None,
) -> list[dict]:
    """合并本集锚点与项目注册表锚点；同 char_key 时本集条目的描述/参照帧优先。

    本集锚点来自当前集画面，换装或年龄变化时比历史注册表更贴近本集外观；
    注册表只补充本集没提取到的角色键，避免续集里主角因样本缺失退化成别名。
    """

    merged: list[dict] = []
    seen: set[str] = set()
    for anchor in episode_anchors or []:
        if not isinstance(anchor, dict):
            continue
        char_key = str(anchor.get("char_key") or "").strip()
        desc = str(anchor.get("desc") or "").strip()
        if not _valid_char_key(char_key) or not desc or char_key in seen:
            continue
        seen.add(char_key)
        merged.append(
            {
                "char_key": char_key,
                "desc": desc,
                "ref_frame": Path(str(anchor.get("ref_frame") or "")).name,
            }
        )
        if len(merged) >= MAX_ANCHORS:
            return merged
    for anchor in known_character_anchors(known_characters):
        if anchor["char_key"] in seen:
            continue
        seen.add(anchor["char_key"])
        merged.append(anchor)
        if len(merged) >= MAX_ANCHORS:
            break
    return merged


def merge_into_registry(
    registry_path: Path,
    anchors: list[dict],
    video_id,
    ep_no,
) -> dict:
    """把本集锚点合并进项目注册表，返回合并后的注册表。

    同一 char_key 只追加一次该集 appearance：项目续跑或集级锚点缓存复用
    会重复合并同一集，按 (video_id, ep_no) 去重可避免 appearances 膨胀。
    模型返回的新 char_key 直接加入；已有角色的 desc 保持首次定义，避免
    不同集描述来回覆盖导致键语义漂移。
    """

    path = Path(registry_path)
    registry = load_registry(path)
    by_key = {item["char_key"]: item for item in registry["characters"]}
    for anchor in anchors or []:
        if not isinstance(anchor, dict):
            continue
        char_key = str(anchor.get("char_key") or "").strip()
        desc = str(anchor.get("desc") or "").strip()
        ref_frame = Path(str(anchor.get("ref_frame") or "")).name
        if not _valid_char_key(char_key) or not desc:
            continue
        entry = by_key.get(char_key)
        if entry is None:
            entry = {"char_key": char_key, "desc": desc, "appearances": []}
            registry["characters"].append(entry)
            by_key[char_key] = entry
        seen = {
            (str(item.get("video_id")), str(item.get("ep_no")))
            for item in entry["appearances"]
        }
        identity = (str(video_id), str(ep_no))
        if identity in seen:
            continue
        entry["appearances"].append(
            {"video_id": video_id, "ep_no": ep_no, "ref_frame": ref_frame}
        )
    _write_registry(path, registry)
    return registry


def _normalize_anchors(items: list[AnchorItem], frame_names: list[str]) -> list[dict]:
    """去重、封顶并修正虚构参照帧；ref_frame 必须能对应真实输入帧。"""

    fallback = frame_names[0] if frame_names else ""
    anchors: list[dict] = []
    seen: set[str] = set()
    for item in items:
        if item.char_key in seen:
            continue
        desc = item.desc.strip()
        if not desc:
            continue
        seen.add(item.char_key)
        ref_frame = Path(item.ref_frame).name
        if ref_frame not in frame_names:
            # 模型偶发把相邻场景帧或想象帧名写进 ref_frame；回落到首帧，
            # 至少保证 L1 能拿到一张真实存在的该场景图片。
            ref_frame = fallback
        anchors.append(
            {
                "char_key": item.char_key,
                "desc": desc,
                "ref_frame": ref_frame,
            }
        )
        if len(anchors) >= MAX_ANCHORS:
            break
    return anchors


def build_anchors(
    frames: list[tuple[str, str]],
    client,
    *,
    video_id=None,
    ep: int = 1,
    force: bool = False,
    known_characters: list[dict] | None = None,
) -> list[dict]:
    """构建角色锚点库；有缓存直接加载，force=True 时重新调用视觉模型。

    返回 [] 表示连续 MAX_ANCHOR_ATTEMPTS 次都没有提取到主要角色，调用方应按
    无锚点降级，并把降级原因写进 l1.json warnings。空结果会落空缓存，但读取
    侧把空缓存视为无效，下次分析仍会重建。无帧等无法发起提取的情况抛
    AnchorBuildError。known_characters 为项目注册表中的已有角色，用于让
    同一人物跨集沿用原 char_key。
    """

    if video_id is not None and not force:
        cached = load_cached_anchors(video_id)
        if cached is not None:
            return cached

    usable = [
        (name, data_url)
        for name, data_url in frames
        if name and data_url
    ][:MAX_SOURCE_FRAMES]
    if not usable:
        raise AnchorBuildError("无可用帧，无法构建角色锚点库")

    # 注册表里的参照帧是跨集换装消歧的唯一视觉依据；缺图角色仍以文本身份注入。
    known_with_frames = resolve_known_frames(known_characters)
    messages = build_anchor_messages(
        usable, ep, known_characters=known_with_frames
    )
    frame_names = [name for name, _url in usable]
    anchors: list[dict] = []
    for attempt in range(1, MAX_ANCHOR_ATTEMPTS + 1):
        library = chat_card(
            client,
            messages,
            AnchorLibrary,
            context="角色锚点库",
        )
        anchors = _normalize_anchors(library.anchors, frame_names)
        if anchors:
            break
        if attempt < MAX_ANCHOR_ATTEMPTS:
            logger.info(
                "角色锚点提取结果为空，重试第 %d 次（最多 %d 次尝试）",
                attempt,
                MAX_ANCHOR_ATTEMPTS,
            )
    if video_id is not None:
        # 空结果也落盘，让产物可追溯；load_cached_anchors 会把空数组当无效
        # 缓存重新构建，因此不会锁死整集。
        _write_anchors(anchor_path(video_id), video_id, ep, anchors)
    if not anchors:
        logger.info(
            "角色锚点连续 %d 次为空，已落空缓存并按无锚点继续", MAX_ANCHOR_ATTEMPTS
        )
    return anchors
