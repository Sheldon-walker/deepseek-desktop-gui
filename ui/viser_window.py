"""Viser 交互视图窗口：把本地 Viser 页面嵌进桌面 GUI 的 WebView2 里。

与独立网页预览并行——同一个 URL 既能用系统浏览器打开，也能在这里内嵌查看。
"""

from __future__ import annotations

import tkinter as tk
from tkinter import messagebox

import customtkinter as ctk

from dskit.config import data_dir

from . import theme, wv2


class ViserWindow(ctk.CTkToplevel):
    def __init__(self, master, url: str, title: str = "交互几何视图", *, large: bool = False) -> None:
        super().__init__(master)
        self._url = str(url or "")
        self._wv: wv2.WebView | None = None
        self._sync_job = None
        self.withdraw()
        self.title(title)
        self.configure(fg_color=theme.COLORS["bg"])
        self.transient(master)
        width, height = (1180, 800) if large else (960, 680)
        self.geometry(self._center(width, height))
        self.minsize(560, 420)
        self._host = tk.Frame(self, bg=theme.COLORS["bg"], highlightthickness=0, bd=0)
        self._host.pack(fill="both", expand=True)
        self._host.bind("<Configure>", self._on_resize)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.after(30, self._init_webview)
        self.after(60, self._poll)
        self.deiconify()
        self.lift()
        self.after(120, lambda: self.focus_force())

    def _center(self, w: int, h: int) -> str:
        self.update_idletasks()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        return f"{w}x{h}+{max(0, (sw - w) // 2)}+{max(0, (sh - h) // 2 - 24)}"

    # ---------------------------------------------------------------- WebView
    def _init_webview(self) -> None:
        try:
            self._wv = wv2.WebView(
                self._host.winfo_id(),
                user_data_folder=str(data_dir() / "webview2_viser"),
                on_ready=self._on_ready,
                on_error=lambda msg: messagebox.showerror(
                    "交互视图", f"页面加载失败：{msg}", parent=self
                ),
            )
        except Exception as exc:  # noqa: BLE001
            messagebox.showerror("交互视图", f"无法创建内置浏览器：{exc}", parent=self)
            self._close()

    def _on_ready(self) -> None:
        if not self._wv:
            return
        self._wv.navigate(self._url)
        self._sync_bounds()
        self._wv.set_visible(True)

    def _on_resize(self, _event=None) -> None:
        if self._sync_job is None:
            self._sync_job = self.after(25, self._run_sync)

    def _run_sync(self) -> None:
        self._sync_job = None
        self._sync_bounds()

    def _sync_bounds(self) -> None:
        if not self._wv or not self._wv.is_ready:
            return
        try:
            self._wv.set_bounds(
                0, 0, max(1, self._host.winfo_width()), max(1, self._host.winfo_height())
            )
        except Exception:  # noqa: BLE001
            pass

    def _poll(self) -> None:
        if self._wv:
            try:
                self._wv.poll()
            except Exception:  # noqa: BLE001
                pass
        if self.winfo_exists():
            self.after(30, self._poll)

    def _close(self) -> None:
        try:
            if self._wv:
                self._wv.close()
        except Exception:  # noqa: BLE001
            pass
        self.destroy()
