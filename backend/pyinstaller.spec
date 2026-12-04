# -*- mode: python ; coding: utf-8 -*-
# PyInstaller one-file 构建：单文件自包含，直接作为 Tauri externalBin 分发
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

hiddenimports = collect_submodules("sqlalchemy.dialects.sqlite") + [
    "multipart",
    "python_multipart",
    "httpx",
    # yt-dlp 打包后经 Python API 调用（cc_probe），extractor 需整包收集
    "yt_dlp",
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
] + collect_submodules("yt_dlp") + collect_submodules("playwright")

# Windows 运行时用系统 Edge（channel="msedge"），避免把 Chromium 打进安装包；
# Playwright 自带的 Node 驱动必须随包分发，否则打包后启动浏览器会报错。
_playwright_datas = collect_data_files("playwright", includes=["driver/**"])

# ffmpeg 及构建包提供的运行时 DLL 随包分发：用户机器不应要求预装 ffmpeg。
# 目标目录保持 binaries/win 与开发目录一致，find_ffmpeg 才能在 _MEIPASS 下按同一相对路径命中。
_ffmpeg = Path(SPECPATH) / "binaries" / "win" / "ffmpeg.exe"
_ffmpeg_runtime_dlls = sorted(_ffmpeg.parent.glob("*.dll"))
if not _ffmpeg.is_file():
    raise SystemExit(
        "缺少 backend/binaries/win/ffmpeg.exe；"
        "请先在 Windows 上运行 scripts/build_backend.ps1 下载 static ffmpeg"
    )

a = Analysis(
    ["app/main.py"],
    pathex=[],
    binaries=[(str(path), "binaries/win") for path in _ffmpeg_runtime_dlls],
    datas=[
        ("migrations", "migrations"),
        ("alembic.ini", "."),
        (str(_ffmpeg), "binaries/win"),
        *_playwright_datas,
    ],
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=["tkinter"],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="dramatear-backend",
    debug=False,
    strip=False,
    upx=False,
    console=False,
)
