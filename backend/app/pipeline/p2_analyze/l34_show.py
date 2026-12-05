"""L3 弧卡与 L4 全剧卡调用器。

V1 的 TikTok 切片是单集主形态，按工作流文档 8.2/8.3 实证走降级路径：
L3 保留债账本/信息差账本，L4 输出精简全剧卡并强制 partial 标记与分布口径说明。
"""

from __future__ import annotations

from app.pipeline.p2_analyze._llm import chat_card
from app.pipeline.p2_analyze.prompts import (
    SINGLE_EPISODE_NOTE,
    build_l3_messages,
    build_l4_messages,
)
from app.pipeline.p2_analyze.schemas import ArcCard, ShowCard


def is_partial(episode_cards: list) -> bool:
    """单集素材无法做跨集统计，统一走降级标注。"""

    return len(episode_cards) < 2


def run_l3(
    episode_cards: list,
    *,
    client,
    character_names: dict[int, list[str]] | None = None,
) -> ArcCard:
    """生成 L3 弧卡；单集时只保留本集可证实的账本。"""

    partial = is_partial(episode_cards)
    messages = build_l3_messages(
        episode_cards, partial=partial, character_names=character_names
    )
    # 多集聚合输入长、思考久，单次超时放宽到 10 分钟
    card = chat_card(
        client,
        messages,
        ArcCard,
        context="L3 弧卡",
        timeout=600.0,
        auto_repair=True,
    )
    if partial and not card.partial:
        card = card.model_copy(update={"partial": True})
    return card


def run_l4(
    arc_cards: list,
    episode_cards: list,
    *,
    client,
    data_card: dict | None = None,
    character_names: dict[int, list[str]] | None = None,
) -> ShowCard:
    """生成 L4 全剧卡；单集时强制 partial 与「单集样本」分布说明。"""

    partial = is_partial(episode_cards)
    messages = build_l4_messages(
        arc_cards,
        episode_cards,
        data_card=data_card,
        partial=partial,
        character_names=character_names,
    )
    card = chat_card(
        client,
        messages,
        ShowCard,
        context="L4 全剧卡",
        timeout=600.0,
        auto_repair=True,
    )
    if partial:
        # 口径说明不交给模型自由发挥，避免单集样本被渲染成全剧结论。
        card = card.model_copy(
            update={"partial": True, "hook_distribution_note": SINGLE_EPISODE_NOTE}
        )
    return card
