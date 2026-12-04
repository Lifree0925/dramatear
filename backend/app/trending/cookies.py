"""管理用户主动导入的 TikTok 会话；不读取浏览器配置。"""

from __future__ import annotations

import re
import tempfile
import time
from pathlib import Path
from typing import Any

from app.core.config import settings

AUTH_ERROR_MESSAGE = "请先在热播榜导入有效的 TikTok 会话文件"
MAX_SESSION_BYTES = 256 * 1024
_HTTP_ONLY = "#HttpOnly_"
_HEADER = "# Netscape HTTP Cookie File\n\n"
_DOMAIN = re.compile(r"\.?(?:[a-z0-9-]+\.)*tiktok\.com\Z", re.ASCII)
_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9a-zA-Z-]+\Z", re.ASCII)


class TrendingAuthError(Exception):
    """未配置有效的会话。"""


def cookie_file_path() -> Path:
    return settings.data_dir / "trending" / "session.txt"


def _parse(text: str) -> list[dict[str, Any]]:
    now = int(time.time())
    result: list[dict[str, Any]] = []
    for line in text.splitlines():
        http_only = line.startswith(_HTTP_ONLY)
        if http_only:
            line = line[len(_HTTP_ONLY):]
        elif not line or line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) != 7:
            continue
        domain, subdomains, path, secure, expires, name, value = parts
        domain = domain.lower()
        flag = subdomains.upper()
        if (
            not _DOMAIN.fullmatch(domain)
            or flag not in {"TRUE", "FALSE"}
            or secure.upper() not in {"TRUE", "FALSE"}
            or not path.startswith("/")
            or not _NAME.fullmatch(name)
            or not value
            or any(ord(char) < 32 or ord(char) == 127 for char in path + value)
            or not re.fullmatch(r"[0-9]{1,12}", expires, re.ASCII)
        ):
            continue
        expiration = int(expires)
        if expiration and not now < expiration <= 253402300799:
            continue
        domain = ("." if flag == "TRUE" else "") + domain.lstrip(".")
        result.append(
            {
                "domain": domain,
                "path": path,
                "secure": secure.upper() == "TRUE",
                "httpOnly": http_only,
                "expires": expiration or -1,
                "name": name,
                "value": value,
            }
        )
    return result


def _load() -> list[dict[str, Any]]:
    try:
        with cookie_file_path().open("rb") as file:
            raw = file.read(MAX_SESSION_BYTES + 1)
        if len(raw) <= MAX_SESSION_BYTES:
            return _parse(raw.decode("utf-8-sig"))
    except (OSError, UnicodeError):
        pass
    return []


def has_session() -> bool:
    return bool(_load())


def remove_session() -> None:
    cookie_file_path().unlink(missing_ok=True)


def import_session(raw: bytes) -> None:
    if len(raw) > MAX_SESSION_BYTES:
        raise ValueError("会话文件不能超过 256 KB")
    try:
        cookies = _parse(raw.decode("utf-8-sig"))
    except UnicodeError:
        cookies = []
    if not cookies:
        raise ValueError("文件中没有有效的 TikTok 会话，请选择 Netscape 格式的 .txt 文件")

    path = cookie_file_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = []
    for cookie in cookies:
        domain = cookie["domain"]
        lines.append("\t".join((
            (_HTTP_ONLY if cookie["httpOnly"] else "") + domain,
            "TRUE" if domain.startswith(".") else "FALSE",
            cookie["path"],
            "TRUE" if cookie["secure"] else "FALSE",
            str(max(0, cookie["expires"])),
            cookie["name"],
            cookie["value"],
        )))
    with tempfile.NamedTemporaryFile(
        mode="w", dir=path.parent, prefix=".session-", encoding="utf-8", delete=False
    ) as file:
        temp = Path(file.name)
        try:
            file.write(_HEADER + "\n".join(lines) + "\n")
            file.close()
            temp.replace(path)
        finally:
            if not file.closed:
                file.close()
            temp.unlink(missing_ok=True)


def sync_cookiefile() -> Path:
    if not has_session():
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)
    return cookie_file_path()


def get_playwright_cookies() -> list[dict[str, Any]]:
    cookies = _load()
    if not cookies:
        raise TrendingAuthError(AUTH_ERROR_MESSAGE)
    return cookies
