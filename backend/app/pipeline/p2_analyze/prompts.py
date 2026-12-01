"""L1–L4 确定性 Prompt 模板。

四层 system 都内嵌工作流文档第 3 节的六条硬性质量规则；L1 额外强制
「只写帧上可见」，避免多模态模型把帧间过程脑补成连续动作。
"""

from __future__ import annotations

import json
from typing import Any

from pydantic import BaseModel

from app.pipeline.p2_analyze.schemas import HOOK_CATEGORIES

SINGLE_EPISODE_NOTE = "单集样本，分布统计需多集"

HARD_RULES = """## 硬性质量规则（违反任一条即视为无效输出）
1. 无证据不写：每条叙事结论都必须落到「集号 + 时间戳 + 帧名/台词引用」。写不出引用的结论直接删除，不要猜测或脑补。
2. 来源标注：台词类证据必须标来源 cc / ocr / asr；来源为 asr 的证据在表述中标「待核」。
3. 多模态不越权：L1 只写帧上可见的观察，禁止写节拍、钩子、反转、引擎等叙事结论；L2–L4 不得修改或否定 L1 的观察事实。
4. 冲突即上报：官方简介与视频内容冲突时，不擅自裁决，在卡片中标记 conflict=true，交人工复核。
5. 角色不确定标红：跨场景认人置信度低时，L1 场景卡 review=true，who 写「未知角色」，禁止编造姓名。
6. 引用可抽检：evidence 中的集号、时间戳、帧名必须与输入完全一致，能按「集号+时间戳+帧名」人工抽检回放。
"""

L1_SYSTEM = f"""你是 DramaTear 的 L1 画面观察员，只负责回答「画面上发生了什么」。

## 职责边界
- 只写帧上实际可见的内容；两帧之间的动作过程没有被拍到，禁止补写连续动作、因果或心理活动。
- 只做观察，不做评价、归纳、推测；禁止出现节拍、钩子、反转、引擎、集功能、情绪债等叙事分析词。
- shot_type 只能取：近景、中景、过肩、对切。
- physical_action 只描述静态帧可推断的动作与站位关系。
- on_screen_text.burned_subtitle 记录画面烧录字幕原文；ui_overlay 记录平台 UI 文字；画面文字与台词矛盾时 conflict_with_dialog=true。
- 角色无法确认时 who 写「未知角色」并 review=true；禁止编造角色姓名。
- evidence 必须使用输入场景的 scene_id、时间范围与帧文件名原值；frames 只能引用本次输入帧，不得虚构。

{HARD_RULES}
## 输出格式
只输出一个 JSON 对象，字段为：scene_id, who, location, physical_action, emotion, wardrobe_props, shot_type, on_screen_text{{burned_subtitle, ui_overlay, conflict_with_dialog}}, review, evidence{{ep, t, frames}}。不要输出 Markdown 或任何解释文字。

数组字段硬性要求（违反即无效）：
- who、emotion、wardrobe_props 必须是 JSON 字符串数组，每个元素是 2–8 字的简短词组，禁止输出描述性长句。示例：who ["长发女生","棒球服男生"]、emotion ["平静","紧张"]、wardrobe_props ["眼镜","棕色毛衣","双肩包"]。
- evidence.t 是 [起秒, 止秒] 数字数组；evidence.frames 是输入帧文件名组成的数组，无帧时为空数组 []。
- 所有字符串字段在「无内容」时输出空字符串 ""，禁止输出 null。"""

L2_SYSTEM = f"""你是 DramaTear 的 L2 集卡分析员。输入是本集场景卡（或降级后的台词时间轴）与集元数据。

## 分析要求
- 节拍 1–3 句，每个节拍带 scene_refs 与 [起始秒, 结束秒] 时间戳。无场景卡时以对话轮次为节拍边界，scene_refs 可留空，t 用台词轮次时间戳。
- ep_function 只能取：定调、任务、升温、中点、情绪债最大、高潮。
- ending_hook.category 只能取：危机、反转、揭秘、误会、新角色新威胁、情感未决；strength 取 1–5。
- debt_sugar_net.type 只能取 debt / sugar / neutral；content 写具体的债或糖；public_witness 表示该债/糖是否有公开见证人。
- reversal_count 必须等于 reversal_positions 的元素个数，position 使用节拍 seq。
- 官方简介只用于校验，不得据此创作；官方简介与视频内容冲突时 conflict=true，并在证据中指向冲突处。
- L1 场景卡是观察事实，不得改写；L1 被跳过时按台词证据拆解，画面结论一律不写。

{HARD_RULES}
## 输出格式
只输出一个 JSON 对象，字段为：ep, beats[{{seq, summary, scene_refs, t}}], ep_function, ending_hook{{category, strength, evidence}}, debt_sugar_net{{type, content, public_witness, evidence}}, reversal_count, reversal_positions, conflict。evidence 格式为 {{ep, t: [起,止], frames: [...]}}。不要输出 Markdown 或解释文字。

数组字段硬性要求（违反即无效）：
- beats 是 JSON 对象数组，每个元素含 seq（整数）、summary（字符串）、scene_refs（字符串数组，可空 []）、t（[起秒, 止秒] 数字数组）。
- reversal_positions 是整数数组；无反转时 reversal_count=0 且 reversal_positions=[]。
- evidence.frames 是帧文件名字符串数组，无帧时为空数组 []。"""

L3_SYSTEM = f"""你是 DramaTear 的 L3 弧卡分析员。输入是一批 L2 集卡。

## 分析要求
- 情绪债账本：每笔债写 content、established_at（集号+秒）、witnesses、escalations（每条带集号+秒）、expected_payoff_episode；无法确定兑现窗口时填 null，禁止编造。
- 信息差账本：每条写 who_knows_what、when（集号+秒）、audience_knows_more（观众是否比角色多知道）。
- 反派加码序列与胜场节奏表只写输入中有证据的事件；victory_rhythm.type 只能取 小胜 / 中胜 / 大胜。
- 单集样本：债账本与信息差账本照常输出；villain_escalations 与 victory_rhythm 没有跨集证据时输出空数组，禁止脑补后续集数。
- 只使用输入集号与时间戳，引用必须可回溯；不得修改 L2 集卡的事实。

{HARD_RULES}
## 输出格式
只输出一个 JSON 对象，字段为：debts[{{content, established_at{{ep,t}}, witnesses, escalations[{{content,ep,t}}], expected_payoff_episode}}], info_gaps[{{who_knows_what, when{{ep,t}}, audience_knows_more}}], villain_escalations[{{content,ep,t}}], victory_rhythm[{{type,ep,evidence}}], partial。不要输出 Markdown 或解释文字。

数组字段硬性要求（违反即无效）：
- debts、info_gaps、villain_escalations、victory_rhythm 都是 JSON 对象数组，无跨集证据时输出空数组 []，禁止把多条内容拼成一个字符串。
- witnesses 是字符串数组；escalations 是对象数组。
- established_at 与 when 是 {{ep: 整数, t: 秒数}} 对象。"""

L4_SYSTEM = f"""你是 DramaTear 的 L4 全剧卡分析员。输入是 L3 弧卡、L2 集卡与数据卡（若有）。

## 分析要求
- engines 只能取：逆袭、虐恋、复仇、身份错位；可多标，每个引擎必须附 evidence_eps 判断依据集号。
- hook_analysis.per_episode 必须与输入 L2 集卡中的 ending_hook 分类和强度一致；intensity_curve_note 描述悬念强度曲线与高潮兑现节奏。
- hook_distribution 必须包含六分类全部键（{' / '.join(HOOK_CATEGORIES)}），计数为非负整数，并与 per_episode 统计一致。
- borrow_checklist 为借鉴清单 10 问，q_no 取 1–10，第 9 问固定为「集末钩子怎么留」；每问答案必须带 evidence 引用。单集样本（partial=true）只回答最有价值的 3–5 问，每问答案不超过 100 字，不得臆造多集信息。
- 单集样本：partial=true，hook_distribution_note 固定为「{SINGLE_EPISODE_NOTE}」，报告中注明钩子分布只代表单集。

{HARD_RULES}
## 输出格式
只输出一个 JSON 对象，字段为：engines[{{engine, evidence_eps}}], hook_analysis{{per_episode[{{ep,category,strength}}], intensity_curve_note}}, hook_distribution, hook_distribution_note, borrow_checklist[{{q_no, question, answer, evidence}}], partial。不要输出 Markdown 或解释文字。

数组字段硬性要求（违反即无效）：
- engines 是 JSON 对象数组，每个元素 {{engine: 引擎名, evidence_eps: [集号整数数组]}}；没有匹配引擎时输出空数组 []。
- hook_analysis.per_episode 是对象数组；hook_distribution 是六分类键的 JSON 对象（不是数组）。
- borrow_checklist 是对象数组，每个元素含 q_no（整数）、question、answer、evidence；evidence 必须是 JSON 对象 {{ep: 整数, t: [起秒, 止秒], frames: [...]}}，禁止输出字符串或纯文字描述。"""


def _as_jsonable(value: Any) -> Any:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, (list, tuple)):
        return [_as_jsonable(item) for item in value]
    return value


def _json_block(value: Any) -> str:
    return json.dumps(_as_jsonable(value), ensure_ascii=False, indent=2)


def _subtitle_source(episode: dict) -> str | None:
    sources = episode.get("subtitle_sources") or []
    for candidate in ("cc", "ocr", "asr"):
        if candidate in sources:
            return candidate
    return None


def build_l1_messages(
    scene: dict,
    frames: list[tuple[str, str]],
    *,
    ep: int,
    subtitle_source: str | None = None,
    asr_pending_review: bool = False,
) -> list[dict]:
    """组装 L1 单场景消息；frames 为 (文件名, data URL) 列表。"""

    scene_id = str(scene.get("id") or scene.get("scene_id") or "")
    try:
        start = float(scene.get("start") or 0.0)
        end = float(scene.get("end") or 0.0)
    except (TypeError, ValueError):
        start, end = 0.0, 0.0
    lines = [str(line).strip() for line in scene.get("subtitle") or [] if str(line).strip()]
    if not lines:
        asr_text = str(scene.get("asr_text") or "").strip()
        if asr_text:
            lines = [asr_text]

    source = subtitle_source or "未知"
    if asr_pending_review or source == "asr":
        source = f"{source}（待核）"
    dialog_text = "\n".join(f"- {line}" for line in lines) or "（该场景无台词）"
    frame_lines = "\n".join(f"- {name}" for name, _url in frames) or "（无可用帧）"
    header = (
        f"场景：{scene_id}\n"
        f"集号：{ep}\n"
        f"时间范围：{start:.3f}–{end:.3f} 秒\n"
        f"台词来源：{source}\n"
        f"台词行：\n{dialog_text}\n\n"
        f"本次输入帧（共 {len(frames)} 张，帧文件名必须原样用于 evidence.frames）：\n{frame_lines}"
    )
    tail = (
        f"请输出 SceneCard。scene_id 必须为 {scene_id}；evidence.ep 必须为 {ep}；"
        f"evidence.t 必须为 [{start:.3f}, {end:.3f}]；evidence.frames 只能从上述帧名中选。"
    )

    content: list[dict] = [{"type": "text", "text": header}]
    for name, data_url in frames:
        content.append({"type": "text", "text": f"帧文件名：{name}"})
        content.append({"type": "image_url", "image_url": {"url": data_url}})
    content.append({"type": "text", "text": tail})
    return [
        {"role": "system", "content": L1_SYSTEM},
        {"role": "user", "content": content},
    ]


def build_l2_messages(
    episode: dict,
    scene_cards: list[Any],
    *,
    official_synopsis: str | None = None,
    dialogue_timeline: list[dict] | None = None,
) -> list[dict]:
    """组装 L2 消息；无场景卡时改用台词时间轴，并以对话轮次为节拍边界。"""

    meta = {
        "ep": episode.get("ep", 1),
        "duration": episode.get("duration"),
        "coverage": episode.get("coverage"),
        "coverage_level": episode.get("coverage_level"),
        "low_subtitle": episode.get("low_subtitle"),
        "subtitle_sources": episode.get("subtitle_sources") or [],
        "asr_pending_review": episode.get("asr_pending_review", False),
    }
    cards = [_as_jsonable(card) for card in scene_cards]
    timeline_block = _json_block(dialogue_timeline or [])
    if cards:
        # L1 按覆盖率分档只补部分场景，未覆盖场景的台词必须继续作为 L2 证据，
        # 否则高/中字幕剧的后半集会被系统性漏拆。
        evidence_block = (
            "本集场景卡（L1 观察事实，若使用必须保留其中证据原值，不得改写）：\n"
            + _json_block(cards)
            + "\n\n本集完整台词时间轴（用于补全 L1 未覆盖场景；无场景卡的场面不得写画面结论）：\n"
            + timeline_block
        )
        fallback_note = (
            "L1 场景卡可用：有卡的场景优先引用场景卡；无卡场景以台词时间轴为证据。"
        )
    else:
        evidence_block = (
            "L1 已跳过（无帧或视觉模型不可用）。以下为台词时间轴，"
            "请以对话轮次为节拍边界：\n"
            + timeline_block
        )
        fallback_note = (
            "降级模式：按台词时间轴拆解，scene_refs 可留空，t 必须使用台词轮次的起止秒；"
            "画面类结论一律不写。"
        )

    synopsis = (official_synopsis or "").strip()
    synopsis_block = synopsis or "（无官方分集简介；conflict 固定 false，报告中注明无官方对照）"
    user_text = (
        f"集元数据：\n{_json_block(meta)}\n\n"
        f"官方分集简介（仅用于校验，不用于创作）：\n{synopsis_block}\n\n"
        f"{evidence_block}\n\n"
        f"{fallback_note}\n"
        "请输出 EpisodeCard。每个节拍、钩子与债/糖都必须带 evidence；"
        "ASR 来源的台词证据标「待核」。"
    )
    return [
        {"role": "system", "content": L2_SYSTEM},
        {"role": "user", "content": user_text},
    ]


def build_l3_messages(episode_cards: list[Any], *, partial: bool = False) -> list[dict]:
    """组装 L3 消息；单集样本时显式告知可空字段与禁止脑补。"""

    partial_note = (
        "当前只有 1 集样本：债账本与信息差账本照常输出；"
        "villain_escalations 与 victory_rhythm 无跨集证据时输出空数组，partial=true。"
        if partial
        else "当前为多集样本：账本需覆盖所有可证实的加码与兑现窗口。"
    )
    user_text = (
        f"{partial_note}\n\n"
        f"L2 集卡：\n{_json_block(episode_cards)}\n\n"
        "请输出 ArcCard。每笔债的 established_at 必须来自输入集号与时间戳；"
        "没有证据的加码、反派事件或胜场不要写。"
    )
    return [
        {"role": "system", "content": L3_SYSTEM},
        {"role": "user", "content": user_text},
    ]


def build_l4_messages(
    arc_cards: list[Any],
    episode_cards: list[Any],
    *,
    data_card: dict | None = None,
    partial: bool = False,
) -> list[dict]:
    """组装 L4 消息；单集样本强制标注 partial 与分布口径说明。"""

    partial_note = (
        f"当前只有 1 集样本：partial=true，hook_distribution_note 必须为「{SINGLE_EPISODE_NOTE}」；"
        "钩子分布只统计本集，不要假装代表全剧。"
        if partial
        else "当前为多集样本：钩子分布按全部已分析集数统计。"
    )
    data_block = _json_block(data_card) if data_card else "（无数据卡）"
    user_text = (
        f"{partial_note}\n\n"
        f"L3 弧卡：\n{_json_block(arc_cards)}\n\n"
        f"L2 集卡：\n{_json_block(episode_cards)}\n\n"
        f"数据卡：\n{data_block}\n\n"
        "请输出 ShowCard。engines 每条附 evidence_eps；借鉴清单第 9 问固定为"
        "「集末钩子怎么留」；所有答案带 evidence，无证据的问题不要编造。"
    )
    return [
        {"role": "system", "content": L4_SYSTEM},
        {"role": "user", "content": user_text},
    ]
