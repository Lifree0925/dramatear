"""抓取 TikTok 短剧美国热播榜与剧集列表。

榜单/剧集接口依赖页面运行时生成的签名参数，直接请求 API 会被拒；因此必须用
真实浏览器打开页面并监听 XHR 响应。每次抓取新开无头 Chromium 并注入本机
Chrome 登录 cookie，浏览器用完即关，避免长驻进程泄漏资源。
"""

from __future__ import annotations

import logging
import re
import sys
import time
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from playwright.sync_api import Page, Response

from app.trending import cache
from app.trending.covers import prefetch_covers, prefetch_full_covers
from app.trending.cookies import get_playwright_cookies
from app.trending.themes_zh import translate_themes

logger = logging.getLogger(__name__)

RANKING_PAGE = "https://www.tiktok.com/shortdrama?lang=en"
EPISODE_PAGE = "https://www.tiktok.com/shortdrama/episode/{drama_id}/1?lang=en"
RANKING_API_MARKER = "/api/drama/theme/drama_list/"
EPISODE_API_MARKER = "/api/drama/episode/item_list/"

# 固定 Windows Chrome UA：本机 Chrome 的 cookie 与 UA 匹配可降低风控概率
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
RANKING_TIMEOUT_SECONDS = 45
EPISODE_TIMEOUT_SECONDS = 25
MAX_EPISODES = 10
_UPDATED_PATTERN = re.compile(r"Updated on[^\n]{0,60}")


class TrendingFetchError(Exception):
    """抓取失败；message 直接展示给用户。"""


def _playwright_context():
    # 浏览器组件缺失时，核心 API 仍需要启动。
    try:
        from playwright.sync_api import sync_playwright
    except ImportError as exc:
        raise TrendingFetchError("热播榜浏览器组件不可用，请检查后端安装") from exc
    return sync_playwright()


def _browser_launch_kwargs() -> dict[str, Any]:
    """Windows 安装包不自带 Chromium，优先复用系统 Edge；其他平台用 Playwright 默认 chromium。"""
    kwargs: dict[str, Any] = {
        "headless": True,
        "args": ["--headless=new", "--disable-blink-features=AutomationControlled"],
    }
    if sys.platform == "win32":
        kwargs["channel"] = "msedge"
    return kwargs


def _launch_browser(playwright: Any):
    from playwright.sync_api import Error

    kwargs = _browser_launch_kwargs()
    try:
        return playwright.chromium.launch(**kwargs)
    except Error as exc:
        logger.debug("启动热播榜浏览器失败：%s", exc)
        if "channel" not in kwargs:
            raise TrendingFetchError("无法启动热播榜浏览器，请检查浏览器安装") from exc

    # 用户未安装 Edge 时退回 Playwright 自带 chromium；安装包未内置时同样会失败
    fallback = {key: value for key, value in kwargs.items() if key != "channel"}
    try:
        return playwright.chromium.launch(**fallback)
    except Error as exc:
        raise TrendingFetchError("未找到可用浏览器：请安装 Microsoft Edge 后重试") from exc


def _new_page(browser: Any, cookies: list[dict[str, Any]]) -> Page:
    context = browser.new_context(
        user_agent=USER_AGENT,
        locale="en-US",
        viewport={"width": 1440, "height": 900},
    )
    context.add_cookies(cookies)
    return context.new_page()


def _response_json(response: Response) -> dict[str, Any] | None:
    try:
        payload = response.json()
    except Exception:  # noqa: BLE001 响应体可能已被释放或不是 JSON
        return None
    return payload if isinstance(payload, dict) else None


def _to_int(value: Any) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return 0


def _humanize_count(number: int) -> str:
    if number >= 1_000_000_000:
        return f"{number / 1_000_000_000:.1f}B"
    if number >= 1_000_000:
        return f"{number / 1_000_000:.1f}M"
    if number >= 1_000:
        return f"{number / 1_000:.1f}K"
    return str(number)


def _plays_value(value: Any) -> Any:
    """接口把播放量给成数字字符串，前端按 number 使用，能转就转。"""
    if isinstance(value, str):
        text = value.strip().replace(",", "")
        if text.isdigit():
            return int(text)
    return value


def _plays_label(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, int | float):
        return _humanize_count(int(value))
    text = str(value).strip()
    if not text:
        return None
    try:
        return _humanize_count(int(text.replace(",", "")))
    except ValueError:
        # 接口已给 "150.3M" 一类文案时直接沿用
        return text


def _extract_updated_label(page: Page) -> str | None:
    try:
        text = page.get_by_text(re.compile(r"Updated on")).first.inner_text(timeout=5000)
    except Exception:  # noqa: BLE001 文案不是所有榜单版本都有
        return None
    match = _UPDATED_PATTERN.search(text)
    return (match.group(0) if match else text).strip() or None


def _ranking_callback(sink: list[dict[str, Any]]):
    def _handle(response: Response) -> None:
        if RANKING_API_MARKER not in response.url:
            return
        payload = _response_json(response)
        if payload and payload.get("dramaList"):
            sink.append(payload)

    return _handle


def _episode_callback(sink: list[dict[str, Any]]):
    def _handle(response: Response) -> None:
        if EPISODE_API_MARKER not in response.url:
            return
        payload = _response_json(response)
        if payload and payload.get("itemList"):
            sink.append(payload)

    return _handle


def _parse_ranking(payload: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for index, drama in enumerate(payload.get("dramaList") or [], start=1):
        if not isinstance(drama, dict):
            continue
        first_info = drama.get("firstEpisodeItemInfo") or {}
        first_author = first_info.get("author") or {}
        author = drama.get("author") or {}
        user = author.get("user") or {}
        cover = drama.get("cover") or {}
        urls = cover.get("urlList") or []
        watched = drama.get("numWatched")
        themes = [
            str(theme.get("tagVal"))
            for theme in drama.get("themes") or []
            if isinstance(theme, dict) and theme.get("tagVal")
        ]
        items.append(
            {
                "rank": index,
                "drama_id": str(drama.get("dramaID") or ""),
                "title": str(drama.get("dramaName") or ""),
                "episodes": _to_int(drama.get("numVideos")),
                "plays": _plays_value(watched),
                "plays_label": _plays_label(watched),
                "themes": themes,
                "themes_zh": translate_themes(themes),
                "cover": urls[0] if urls else None,
                "author": author.get("nickname") or user.get("nickname"),
                "author_unique_id": first_author.get("uniqueId") or author.get("uniqueId"),
                "first_item_id": str(first_info.get("id")) if first_info.get("id") else None,
            }
        )
    return items


def _scrape_ranking(cookies: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str | None]:
    captured: list[dict[str, Any]] = []
    deadline = time.monotonic() + RANKING_TIMEOUT_SECONDS
    with _playwright_context() as playwright:
        browser = _launch_browser(playwright)
        try:
            page = _new_page(browser, cookies)
            page.on("response", _ranking_callback(captured))
            page.goto(RANKING_PAGE, wait_until="domcontentloaded", timeout=45_000)
            page.wait_for_timeout(8_000)
            try:
                page.get_by_text("Rankings", exact=True).first.click(timeout=8_000)
            except Exception:  # noqa: BLE001 某些版本默认就在榜单页，点击仅用于确保状态
                logger.debug("未找到 Rankings 入口，继续等待接口响应")
            while not captured and time.monotonic() < deadline:
                page.wait_for_timeout(500)
            updated_label = _extract_updated_label(page) if captured else None
        finally:
            browser.close()

    if not captured:
        raise TrendingFetchError(
            "抓取 TikTok 热播榜超时：请确认 Chrome 已登录 TikTok，并检查网络后重试"
        )
    return _parse_ranking(captured[0]), updated_label


def fetch_ranking(*, refresh: bool = False) -> dict[str, Any]:
    """返回榜单；默认优先使用 1 小时内的本地缓存。"""
    if not refresh:
        cached = cache.load_ranking()
        if cached is not None:
            return {**cached, "from_cache": True}

    cookies = get_playwright_cookies()
    try:
        items, updated_label = _scrape_ranking(cookies)
    except TrendingFetchError:
        raise
    except Exception as exc:  # noqa: BLE001 浏览器异常统一转成用户可读错误
        logger.warning("抓取 TikTok 热播榜失败：%s", exc)
        raise TrendingFetchError(
            "抓取 TikTok 热播榜失败：请确认 Chrome 已登录 TikTok，并检查网络后重试"
        ) from exc

    if not items:
        raise TrendingFetchError("TikTok 热播榜暂无数据，请稍后重试")

    result = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "updated_label": updated_label,
        "items": items,
    }
    cache.save_ranking(result)
    prefetch_covers(result["items"])
    prefetch_full_covers(result["items"])
    return {**result, "from_cache": False}


def _parse_episode_items(payload: dict[str, Any]) -> list[dict[str, Any]]:
    episodes: list[dict[str, Any]] = []
    for item in payload.get("itemList") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        ep = len(episodes) + 1
        title = str(item.get("desc") or "").strip() or f"第{ep}集"
        episodes.append({"ep": ep, "item_id": str(item["id"]), "title": title})
    return episodes


def _scrape_episodes(drama_id: str, cookies: list[dict[str, Any]]) -> list[dict[str, Any]]:
    captured: list[dict[str, Any]] = []
    deadline = time.monotonic() + EPISODE_TIMEOUT_SECONDS
    url = EPISODE_PAGE.format(drama_id=drama_id)
    with _playwright_context() as playwright:
        browser = _launch_browser(playwright)
        try:
            page = _new_page(browser, cookies)
            page.on("response", _episode_callback(captured))
            page.goto(url, wait_until="domcontentloaded", timeout=30_000)
            while not captured and time.monotonic() < deadline:
                page.wait_for_timeout(500)
        finally:
            browser.close()
    return _parse_episode_items(captured[0]) if captured else []


def fetch_episodes(
    drama_id: str,
    first_item_id: str | None = None,
    author_unique_id: str | None = None,
) -> dict[str, Any]:
    """返回剧集列表；接口无数据时用榜单里的首集兜底。

    TikTok 偶发返回空 itemList（风控/临时超时），失败或空结果重试一次，
    避免把瞬时异常误判成「只有一集」。
    """
    cookies = get_playwright_cookies()
    episodes: list[dict[str, Any]] = []
    errors = 0
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            episodes = _scrape_episodes(drama_id, cookies)
        except TrendingFetchError:
            raise
        except Exception as exc:  # noqa: BLE001 浏览器异常统一转成用户可读错误
            errors += 1
            last_error = exc
            logger.warning(
                "抓取剧集列表失败 drama=%s attempt=%s：%s", drama_id, attempt + 1, exc
            )
            episodes = []
            continue
        if episodes:
            break

    if episodes:
        return {"episodes": episodes[:MAX_EPISODES], "fallback": False}
    if errors >= 2 and last_error is not None:
        raise TrendingFetchError("获取剧集列表失败：请检查网络后重试") from last_error
        return {"episodes": episodes[:MAX_EPISODES], "fallback": False}
    if first_item_id:
        return {
            "episodes": [{"ep": 1, "item_id": str(first_item_id), "title": "第1集"}],
            "fallback": True,
        }
    raise TrendingFetchError("获取剧集列表失败：该剧集暂不可访问，请稍后重试")
