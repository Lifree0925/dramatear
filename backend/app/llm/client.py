"""OpenAI 兼容 Chat Completions 同步客户端。

只做非流式 JSON 输出：请求带 response_format=json_object，并在 system 消息里
声明目标 schema 名；返回内容必须能通过 Pydantic schema 校验。
"""

from __future__ import annotations

import base64
import time
from typing import Any

import httpx
from pydantic import BaseModel, ValidationError

from app.llm.errors import ConfigurationError, ProviderError
from app.llm.resolve import EndpointConfig

_BACKOFF_BASE_SECONDS = 1.0
_ERROR_BODY_LIMIT = 300


def normalize_base_url(base_url: str) -> str:
    """归一化用户填写的 Base URL，保证客户端只追加一次 /chat/completions。"""
    url = (base_url or "").strip().rstrip("/")
    suffix = "/chat/completions"
    if url.endswith(suffix):
        url = url[: -len(suffix)].rstrip("/")
    return url


def image_data_url(image_bytes: bytes, mime_type: str = "image/jpeg") -> str:
    """把图片字节编码成 OpenAI 兼容的 data URL，避免上游二次拉取本地文件。"""
    encoded = base64.b64encode(image_bytes).decode("ascii")
    return f"data:{mime_type};base64,{encoded}"


def image_part(image_bytes: bytes, mime_type: str = "image/jpeg") -> dict:
    """构造视觉消息中的 image_url 内容块。"""
    return {
        "type": "image_url",
        "image_url": {"url": image_data_url(image_bytes, mime_type)},
    }


def _with_schema_instruction(messages: list[dict], schema_name: str) -> list[dict]:
    """在不改动调用方列表的前提下，把 schema 名写入 system 消息。"""
    instruction = f"请只输出一个 JSON 对象，字段结构必须符合 {schema_name}。"
    prepared = [dict(message) for message in messages]
    for message in prepared:
        if message.get("role") == "system" and isinstance(message.get("content"), str):
            message["content"] = f"{message['content']}\n\n{instruction}"
            break
    else:
        prepared.insert(0, {"role": "system", "content": instruction})
    return prepared


def _safe_body(response: httpx.Response, api_key: str) -> str:
    """截取上游错误片段用于排障，但必须抹掉可能被回显的 Key。"""
    text = getattr(response, "text", "") or ""
    if api_key:
        text = text.replace(api_key, "***")
    return text[:_ERROR_BODY_LIMIT]


def _parse_content(response: httpx.Response, schema: type[BaseModel]) -> BaseModel:
    try:
        data = response.json()
    except ValueError as exc:
        raise ProviderError(
            "模型服务返回的不是 JSON 响应", status_code=response.status_code
        ) from exc

    try:
        content = data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise ProviderError(
            "模型服务响应缺少 choices[0].message.content",
            status_code=response.status_code,
        ) from exc

    if not isinstance(content, str):
        raise ProviderError(
            "模型返回内容不是字符串，无法按 JSON 解析",
            status_code=response.status_code,
        )

    content = _strip_code_fence(content)
    try:
        return schema.model_validate_json(content)
    except ValidationError as exc:
        raise ProviderError(f"模型返回内容不符合 {schema.__name__} 结构") from exc


def _sleep_before_retry(attempt: int) -> None:
    # 指数退避：首次失败等 1s，第二次 2s，避免瞬时限流被连续重试放大。
    time.sleep(_BACKOFF_BASE_SECONDS * (2**attempt))


def _strip_code_fence(content: str) -> str:
    """剥离 Markdown 代码块包裹。

    部分模型即使带 response_format=json_object 仍偶发用 ```json 包裹输出；
    不剥离会直接导致校验失败，白白重试。
    """
    text = content.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    return text


class LLMClient:
    def __init__(self, cfg: EndpointConfig):
        self.cfg = cfg

    def chat_json(
        self,
        messages: list[dict],
        schema: type[BaseModel],
        *,
        temperature: float = 0.0,
        max_retries: int = 2,
        # GLM-5.3-flash 长输入（多帧场景卡/集卡序列）响应波动大，实测可达 2 分钟+；
        # 120s 过紧会导致两层重试双双超时，任务白跑一轮
        timeout: float = 300.0,
    ) -> BaseModel:
        base_url = normalize_base_url(self.cfg.base_url)
        api_key = self.cfg.api_key
        model_name = (self.cfg.model_name or "").strip()
        if not base_url or not api_key or not model_name:
            # 此处只报告缺失项，绝不回显 Key 内容。
            raise ConfigurationError(
                "模型配置不完整：请先在设置中填写 Base URL、API Key 和模型名"
            )

        url = f"{base_url}/chat/completions"
        headers = {"Authorization": f"Bearer {api_key}"}
        payload: dict[str, Any] = {
            "model": model_name,
            "messages": _with_schema_instruction(messages, schema.__name__),
            "temperature": temperature,
            "response_format": {"type": "json_object"},
            # thinking 类模型（如 GLM-5.3 系列）的推理过程也计入输出预算，
            # 上限不足会截断出空 content（finish_reason=length）
            "max_tokens": 16384,
        }
        retries = max(0, max_retries)

        with httpx.Client(timeout=timeout) as client:
            for attempt in range(retries + 1):
                try:
                    response = client.post(url, json=payload, headers=headers)
                except httpx.TimeoutException as exc:
                    if attempt >= retries:
                        raise ProviderError(
                            f"模型服务请求超时（已尝试 {retries + 1} 次）"
                        ) from exc
                    _sleep_before_retry(attempt)
                    continue
                except httpx.RequestError as exc:
                    # 连接失败通常来自 Base URL 配错或断网，重试无意义。
                    raise ProviderError("无法连接模型服务，请检查 Base URL 与网络") from exc

                status = response.status_code
                if status == 429 or status >= 500:
                    if attempt >= retries:
                        raise ProviderError(
                            f"模型服务返回 HTTP {status}，重试 {retries} 次后仍失败："
                            f"{_safe_body(response, api_key)}",
                            status_code=status,
                        )
                    _sleep_before_retry(attempt)
                    continue
                if status >= 400:
                    raise ProviderError(
                        f"模型服务返回 HTTP {status}：{_safe_body(response, api_key)}",
                        status_code=status,
                    )
                return _parse_content(response, schema)

        # 循环内所有分支都会 return/raise，此处仅满足类型检查。
        raise ProviderError("模型请求未产生有效响应")
