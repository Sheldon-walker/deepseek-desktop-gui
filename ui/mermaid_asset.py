"""本地 Mermaid 运行时资源。

WebView2 的 NavigateToString 有 2MB 硬限制（mermaid.min.js 约 3.5MB），
所以运行时不内联进 HTML，而是由 Python 侧分块通过 postMessage 下发，
前端拼接后一次性注入全局作用域。全程本地文件，不访问网络。
"""

from __future__ import annotations

import sys
from pathlib import Path

# 单块大小：保守取 256KB，避免单条 WebMessage 过大。
CHUNK_SIZE = 256 * 1024


def mermaid_js_path() -> Path:
    """返回 mermaid.min.js 路径（兼容源码运行与 PyInstaller 打包）。"""
    local = Path(__file__).resolve().parent / "vendor" / "mermaid.min.js"
    if local.exists():
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "ui" / "vendor" / "mermaid.min.js"
    return local


def mermaid_chunks() -> list[str]:
    """读取本地 mermaid 库并切成字符串块；文件缺失时返回空列表。"""
    path = mermaid_js_path()
    try:
        source = path.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return []
    if not source:
        return []
    return [source[i : i + CHUNK_SIZE] for i in range(0, len(source), CHUNK_SIZE)]


def push_mermaid(post, enabled: bool = True) -> None:
    """把开关状态与本地 mermaid 库分块下发到前端。

    `post` 是形如 post(type_, data=None) 的可调用对象（window.post / webchat._send）。
    单条 WebMessage 传 256KB 文本，绕过 NavigateToString 的 2MB 硬限制。
    """
    try:
        post("mermaid_config", {"enabled": bool(enabled)})
        chunks = mermaid_chunks()
        total = len(chunks)
        for index, text in enumerate(chunks):
            post("mermaid_chunk", {"i": index, "total": total, "text": text})
    except Exception:
        # 资源缺失/投递失败不应影响对话主流程：前端会保持源码展示
        pass
