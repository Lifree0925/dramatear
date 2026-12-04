"""LLM 卡片调用统一入口：结构校验失败重试一次，再失败显式报错。

Provider 层的 chat_json 负责传输与 JSON 解析；本模块再兜一层 Pydantic 校验，
因为质量规则要求卡片字段与枚举严格可入库，不能把校验失败静默降级。
"""

from __future__ import annotations

import json
from typing import TypeVar

from pydantic import BaseModel, ValidationError

from app.pipeline.p2_analyze.provider import ProviderError

CardT = TypeVar("CardT", bound=BaseModel)


class CardValidationError(RuntimeError):
    """重试后仍未通过 Pydantic 校验的卡片输出。"""


def _is_schema_failure(exc: ProviderError, model: type[BaseModel]) -> bool:
    """Provider 把 Pydantic 校验失败包装成 ProviderError，需要识别出来重试。

    真实 LLMClient 在响应结构不合法时抛
    `ProviderError("模型返回内容不符合 <Schema> 结构")`；HTTP/超时类错误
    不应重试（Provider 内部已按退避处理），因此只认这个结构与 schema 名。
    """

    message = str(exc)
    return "模型返回内容不符合" in message and model.__name__ in message


def chat_card(
    client,
    messages: list[dict],
    model: type[CardT],
    *,
    temperature: float = 0.0,
    context: str = "",
    timeout: float | None = None,
) -> CardT:
    """调用模型并返回校验后的卡片实例；最多尝试两次。

    timeout 供 L3/L4 这类大输入层单独放宽：多集聚合时模型思考时间明显
    长于单场景，沿用默认 300s 会被误判为服务超时。
    """

    last_error: Exception | None = None
    current_messages = messages
    # GLM 输出存在间歇性波动（同场景偶发坏 JSON/字段漂移），重试 2 次
    # 显著降低单场景失败率；L1 失败已有跳过兜底，重试成本可控
    for attempt in range(3):
        try:
            # None 表示沿用 Provider 默认超时，不能把 None 透传成无限等待
            extra = {} if timeout is None else {"timeout": timeout}
            raw = client.chat_json(
                current_messages, model, temperature=temperature, **extra
            )
            if isinstance(raw, model):
                return raw
            return model.model_validate(raw)
        except (ValidationError, json.JSONDecodeError) as exc:
            last_error = exc
        except ProviderError as exc:
            if not _is_schema_failure(exc, model):
                raise
            last_error = exc
        if attempt == 0:
            # 把校验错误回灌给模型，比盲目重试同一条 prompt 更能纠正枚举/字段漂移。
            current_messages = messages + [
                {
                    "role": "user",
                    "content": (
                        f"上一次输出未通过 {model.__name__} 结构校验：{last_error}\n"
                        "请严格按给定字段、枚举与证据格式重新输出完整 JSON，"
                        "不要新增字段，也不要输出 JSON 以外的解释文字。"
                    ),
                }
            ]

    label = context or model.__name__
    raise CardValidationError(f"{label} 输出校验失败（已重试 1 次）：{last_error}")
