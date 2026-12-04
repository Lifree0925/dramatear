"""通过专用 Chrome 或 Edge 配置文件登录 TikTok；会话仅留在浏览器配置文件中。"""

from __future__ import annotations

import logging
import shutil
import threading
import time
from pathlib import Path
from typing import Any

from app.core.config import settings

AUTH_ERROR_MESSAGE = "请先关联 TikTok 账号"
_BIND_TIMEOUT = 300
_logger = logging.getLogger(__name__)
_lock = threading.Lock()
_cancel = threading.Event()
_thread: threading.Thread | None = None
_state: dict[str, Any] = {
    "configured": False,
    "binding": False,
    "browser": None,
    "error": None,
}


class TrendingAuthError(Exception):
    """尚未关联 TikTok 账号。"""


def _browser_marker_path() -> Path:
    return settings.data_dir / "trending" / "browser.txt"


def _profile_path(browser: str) -> Path:
    return settings.data_dir / "trending" / "browser-profiles" / browser


def _logged_in(cookies: list[dict[str, Any]]) -> bool:
    return any(
        cookie.get("name") == "sessionid"
        and cookie.get("value")
        and "tiktok.com" in str(cookie.get("domain") or "").lower()
        for cookie in cookies
    )


def _save_browser_marker(browser: str) -> None:
    marker = _browser_marker_path()
    marker.parent.mkdir(parents=True, exist_ok=True)
    marker.write_text(browser, encoding="utf-8")


def _read_browser() -> str | None:
    try:
        browser = _browser_marker_path().read_text(encoding="utf-8").strip()
    except OSError:
        return None
    return browser if browser in {"chrome", "edge"} and _profile_path(browser).is_dir() else None


def _browser_cookies() -> tuple[str, list[dict[str, Any]]]:
    browser = _read_browser()
    if browser is None:
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)
    with _lock:
        if _state["binding"]:
            raise TrendingAuthError("请先在浏览器完成 TikTok 登录")

    try:
        from playwright.sync_api import sync_playwright

        with sync_playwright() as playwright:
            context = playwright.chromium.launch_persistent_context(
                str(_profile_path(browser)),
                channel="chrome" if browser == "chrome" else "msedge",
                headless=True,
                args=["--disable-blink-features=AutomationControlled"],
                ignore_default_args=["--enable-automation"],
            )
            try:
                cookies = context.cookies(["https://www.tiktok.com"])
            finally:
                context.close()
    except Exception as exc:
        _logger.warning("读取 TikTok 浏览器会话失败（%s）", browser)
        raise TrendingAuthError("无法读取已关联浏览器，请重新关联 TikTok") from exc
    if not _logged_in(cookies):
        _browser_marker_path().unlink(missing_ok=True)
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)
    return browser, cookies


def _cookie_text(cookies: list[dict[str, Any]]) -> str:
    lines = ["# Netscape HTTP Cookie File", ""]
    for cookie in cookies:
        domain = str(cookie.get("domain") or "").lower()
        name = str(cookie.get("name") or "")
        value = str(cookie.get("value") or "")
        if "tiktok.com" not in domain or not name or not value:
            continue
        if any(char in name + value for char in "\t\r\n"):
            continue
        prefix = "#HttpOnly_" if cookie.get("httpOnly") else ""
        lines.append("\t".join((
            prefix + domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            str(cookie.get("path") or "/"),
            "TRUE" if cookie.get("secure") else "FALSE",
            str(max(0, int(cookie.get("expires") or 0))),
            name,
            value,
        )))
    if len(lines) <= 2:
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)
    return "\n".join(lines) + "\n"


def _bind(browser: str) -> None:
    global _thread
    try:
        from playwright.sync_api import Error, sync_playwright

        profile = _profile_path(browser)
        profile.parent.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as playwright:
            label = "Google Chrome" if browser == "chrome" else "Microsoft Edge"
            try:
                context = playwright.chromium.launch_persistent_context(
                    str(profile),
                    channel=browser if browser == "chrome" else "msedge",
                    headless=False,
                    args=["--no-first-run", "--disable-blink-features=AutomationControlled"],
                    ignore_default_args=["--enable-automation"],
                )
            except Error as exc:
                raise RuntimeError(f"无法启动 {label}，请确认浏览器已安装后重试") from exc
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://www.tiktok.com/login", wait_until="domcontentloaded", timeout=15_000)
                with _lock:
                    _state.update(binding=True, error=None)
                deadline = time.monotonic() + _BIND_TIMEOUT
                while time.monotonic() < deadline and not _cancel.wait(1):
                    if _logged_in(context.cookies(["https://www.tiktok.com"])):
                        _save_browser_marker(browser)
                        with _lock:
                            _state.update(configured=True, binding=False, error=None)
                        return
                if not _cancel.is_set():
                    with _lock:
                        _state.update(binding=False, error="登录等待超时，请重新关联")
            finally:
                context.close()
    except Exception as exc:
        _logger.warning("启动 TikTok 浏览器关联失败：%s", exc)
        with _lock:
            _state.update(binding=False, error=str(exc) or "浏览器关联失败")
    finally:
        with _lock:
            if _thread is threading.current_thread():
                _thread = None


def session_state() -> dict[str, Any]:
    with _lock:
        result = dict(_state)
    browser = _read_browser()
    result["configured"] = browser is not None
    if browser is not None and result["browser"] is None:
        result["browser"] = browser
    return result


def start_binding(browser: str) -> dict[str, Any]:
    global _thread
    if browser not in {"chrome", "edge"}:
        raise ValueError("请选择 Chrome 或 Edge")
    with _lock:
        if _thread is not None and _thread.is_alive():
            raise RuntimeError("已有浏览器登录窗口正在等待")
        _cancel.clear()
        _state.update(binding=True, browser=browser, error=None)
        _thread = threading.Thread(target=_bind, args=(browser,), name="tiktok-login", daemon=True)
        _thread.start()
        return dict(_state)


def remove_session() -> None:
    global _thread
    _cancel.set()
    with _lock:
        thread = _thread
    if thread is not None and thread is not threading.current_thread():
        thread.join(timeout=10)
        if thread.is_alive():
            raise OSError("浏览器仍在关闭，请稍后重试")
    _browser_marker_path().unlink(missing_ok=True)
    shutil.rmtree(settings.data_dir / "trending" / "browser-profiles", ignore_errors=True)
    with _lock:
        _state.update(configured=False, binding=False, browser=None, error=None)
        _thread = None
    _cancel.clear()


def sync_cookiefile() -> str:
    _, cookies = _browser_cookies()
    return _cookie_text(cookies)


def get_playwright_cookies() -> list[dict[str, Any]]:
    _, cookies = _browser_cookies()
    return cookies
