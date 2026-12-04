"""榜单结果的本地缓存。

榜单每小时才更新一次，页面抓取要起浏览器且受 TikTok 风控影响，缓存能显著
降低失败率与资源占用；缓存按文件 mtime 判断，进程重启后依然有效。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

from app.core.config import settings

RANKING_CACHE_TTL = 3600


def ranking_cache_path() -> Path:
    return settings.data_dir / "trending" / "ranking_us.json"


def load_ranking(max_age: int = RANKING_CACHE_TTL) -> dict | None:
    path = ranking_cache_path()
    try:
        age = time.time() - path.stat().st_mtime
        if max_age > 0 and age >= max_age:
            return None
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        return None
    return payload


def save_ranking(payload: dict) -> None:
    path = ranking_cache_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)
