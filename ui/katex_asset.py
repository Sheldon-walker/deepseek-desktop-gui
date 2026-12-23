"""本地 KaTeX 运行时资源（数学公式渲染）。

与 mermaid 同一套投递方式：WebView2 的 NavigateToString 有 2MB 硬限制，
而公式样式表里内嵌了 20 个 woff2 字体（约 370KB），所以不塞进 HTML，
改由 Python 侧分块 postMessage 下发，前端拼接后注入。

资源全部来自本地目录，不访问任何 CDN，离线可用：
- vendor/katex/katex.min.js        公式排版引擎（UMD）
- vendor/katex/katex.embedded.css  样式表，字体已转成 data URI
"""

from __future__ import annotations

import sys
from pathlib import Path

# 单块大小与 mermaid 保持一致，避免单条 WebMessage 过大。
CHUNK_SIZE = 256 * 1024


def katex_dir() -> Path:
    """返回 KaTeX 资源目录（兼容源码运行与 PyInstaller 打包）。"""
    local = Path(__file__).resolve().parent / "vendor" / "katex"
    if local.exists():
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "ui" / "vendor" / "katex"
    return local


def _read(name: str) -> str:
    try:
        return (katex_dir() / name).read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return ""


def katex_chunks() -> list[str]:
    """公式引擎脚本分块；文件缺失时返回空列表。"""
    source = _read("katex.min.js")
    if not source:
        return []
    return [source[i : i + CHUNK_SIZE] for i in range(0, len(source), CHUNK_SIZE)]


def katex_css_chunks() -> list[str]:
    """公式样式表分块（已内嵌字体）；文件缺失时返回空列表。"""
    source = _read("katex.embedded.css")
    if not source:
        return []
    return [source[i : i + CHUNK_SIZE] for i in range(0, len(source), CHUNK_SIZE)]


def push_katex(post) -> None:
    """把样式表和引擎分块下发到前端。

    `post` 是形如 post(type_, data=None) 的可调用对象。
    资源缺失或投递失败时静默降级：前端保持 $...$ 原文展示，不影响对话。
    """
    try:
        css = katex_css_chunks()
        for index, text in enumerate(css):
            post("katex_chunk", {"kind": "css", "i": index, "total": len(css), "text": text})
        chunks = katex_chunks()
        for index, text in enumerate(chunks):
            post("katex_chunk", {"kind": "js", "i": index, "total": len(chunks), "text": text})
    except Exception:
        pass
