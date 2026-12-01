# -*- mode: python ; coding: utf-8 -*-
# PyInstaller one-file 构建：单文件自包含，直接作为 Tauri externalBin 分发
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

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
] + collect_submodules("yt_dlp")

# ffmpeg 随包分发：用户机器不应要求预装 ffmpeg。
# 目标目录保持 binaries/win 与开发目录一致，find_ffmpeg 才能在 _MEIPASS 下按同一相对路径命中。
_ffmpeg = Path(SPECPATH) / "binaries" / "win" / "ffmpeg.exe"
if not _ffmpeg.is_file():
    raise SystemExit(
        "缺少 backend/binaries/win/ffmpeg.exe；"
        "请先在 Windows 上运行 scripts/build_backend.ps1 下载 static ffmpeg"
    )

a = Analysis(
    ["app/main.py"],
    pathex=[],
    binaries=[],
    datas=[("migrations", "migrations"), ("alembic.ini", "."), (str(_ffmpeg), "binaries/win")],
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
