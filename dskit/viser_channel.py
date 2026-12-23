"""Viser 交互渲染通道：把 dsvis 收集的通用场景提交给本地 Viser 服务。

一个交互场景对应一个本地 ViserServer（随机空闲端口），服务在应用进程内长期存活；
参数/拖拽变化时拿新参数重跑同一段代码，**只更新变化了的几何节点**，视点、控件、
标注面板和拖拽手柄都保持存活——否则手柄在拖动中被删掉，Viser 会判定手势结束，
表现就是拖动卡顿、断续甚至拖两下就失效。
"""

from __future__ import annotations

import atexit
import hashlib
import math
import socket
import threading
import time
from typing import Any, Callable

import numpy as np
import viser

from . import dsplot, dsvis, viser_html, viser_ui

# 首次导入就给 Viser 前端瘦身：藏掉服务地址/场景树/开发设置等调试项，
# 只留「保存画面 / 重置视角」和参数控件，并把它们翻成中文。
viser_ui.patch_client()

_FIGURES: dict[str, "ViserFigure"] = {}
_REGISTRY_LOCK = threading.RLock()
_PANEL_LABEL = "交互几何 · 已连接"
_STATIC_LABELS = {"__grid", "__light:ambient", "__light:directional"}


def _free_port() -> int:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def _sphere_mesh(radius: float, nu: int = 12, nv: int = 8):
    """生成一个以原点为中心的小球网格，当可拖点的抓取手柄。

    几何放在原点、位置交给节点的 position 属性：拖动时只改 transform，不重建网格。
    """
    verts: list[tuple[float, float, float]] = []
    faces: list[tuple[int, int, int]] = []
    for i in range(nv + 1):
        theta = math.pi * i / nv
        for j in range(nu + 1):
            phi = 2.0 * math.pi * j / nu
            verts.append((
                radius * math.sin(theta) * math.cos(phi),
                radius * math.sin(theta) * math.sin(phi),
                radius * math.cos(theta),
            ))
    for i in range(nv):
        for j in range(nu):
            a = i * (nu + 1) + j
            b = a + 1
            d = a + nu + 1
            c = d + 1
            faces.append((a, b, c))
            faces.append((a, c, d))
    return verts, faces


def figure_key(code: str, caption: str) -> str:
    return hashlib.sha1((str(code) + "\n" + str(caption)).encode("utf-8")).hexdigest()[:16]


class ViserFigure:
    def __init__(self, key: str, code: str, caption: str, params: dict[str, Any] | None = None) -> None:
        self.key = key
        self.code = str(code or "")
        self.caption = str(caption or "")
        self.params: dict[str, float] = {}
        for name, value in (params or {}).items():
            try:
                self.params[str(name)] = float(value)
            except (TypeError, ValueError):
                pass
        self.lock = threading.RLock()
        self.rebuild_fn: Callable[[str, dict, "ViserFigure", bool], Any] | None = None
        self.controls: dict[str, Any] = {}
        self.nodes: list[Any] = []
        self._node_map: dict[str, Any] = {}
        self._node_kinds: dict[str, str] = {}
        self._drag_handles: dict[str, Any] = {}
        self._drag_offsets: dict[str, tuple[float, float, float]] = {}
        # 几何画板式交互：约束投影、轨迹缓冲、滑块动画
        self._constraints: dict[str, Callable] = {}
        self._tracks: dict[str, list[tuple[float, float, float]]] = {}
        self._anim: dict[str, dict] = {}
        self._anim_updating = False
        self.panel: Any = None
        self._panel_html = ""
        self._panel_ts = 0.0
        self.error = ""
        self.server = None
        for _ in range(8):
            try:
                self.server = viser.ViserServer(
                    host="127.0.0.1", port=_free_port(),
                    label=_PANEL_LABEL, verbose=False,
                )
                break
            except Exception:  # noqa: BLE001 - 端口抢占时换一个
                continue
        if self.server is None:
            raise RuntimeError("无法启动本地 Viser 服务")
        # 隐藏 Share：本地 127.0.0.1 服务没有公网分享价值，弹窗还全是英文。
        try:
            self.server.gui.configure_theme(show_share_button=False)
        except Exception:  # noqa: BLE001 - 老版本 Viser 没这个参数也不致命
            pass
        # label 消息不进场景回放：浏览器重连/刷新时重新发一次，避免又冒出英文 Connected。
        try:
            self.server.on_client_connect(
                lambda client: client.gui.set_panel_label(_PANEL_LABEL)
            )
        except Exception:  # noqa: BLE001 - 老版本 Viser 没有这个回调也不致命
            pass

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server.get_port()}/"

    # ------------------------------------------------------------ 节点登记
    def _register(self, label: str, handle: Any, kind: str) -> Any:
        self._node_map[label] = handle
        self._node_kinds[label] = kind
        self.nodes.append(handle)
        return handle

    def _unregister(self, label: str) -> None:
        handle = self._node_map.pop(label, None)
        self._node_kinds.pop(label, None)
        if handle is None:
            return
        try:
            handle.remove()
        except Exception:  # noqa: BLE001
            pass
        if handle in self.nodes:
            self.nodes.remove(handle)
        for name, drag_handle in list(self._drag_handles.items()):
            if drag_handle is handle:
                self._drag_handles.pop(name, None)

    def _clear(self) -> None:
        for label in list(self._node_map):
            self._unregister(label)
        self.nodes = []
        self._drag_handles.clear()
        self._drag_offsets.clear()

    # ------------------------------------------------------------ 视角/灯光
    def _set_camera(self, view: dict[str, float], mode: str) -> None:
        try:
            azim = math.radians(float(view.get("azim", -60.0)))
            elev = math.radians(float(view.get("elev", 20.0)))
            dist = max(2.0, float(view.get("dist", 7.0)))
            x = dist * math.cos(elev) * math.cos(azim)
            y = dist * math.cos(elev) * math.sin(azim)
            z = dist * math.sin(elev)
            cam = self.server.initial_camera
            if mode == "2d":
                cam.position = (0.0, 0.0, dist)
                cam.look_at = (0.0, 0.0, 0.0)
                cam.up = (0.0, 1.0, 0.0)  # InitialCameraConfig 的属性叫 up，不是 up_direction
            else:
                cam.position = (x, y, z)
                cam.look_at = (0.0, 0.0, 0.0)
                cam.up = (0.0, 0.0, 1.0)
        except Exception:  # noqa: BLE001 - 相机 API 版本差异不致命
            pass

    def _lights(self) -> None:
        for name, kwargs in (
            ("环境光", {"intensity": 0.55}),
            ("主光", {"intensity": 1.7}),
        ):
            label = "__light:" + ("ambient" if name == "环境光" else "directional")
            try:
                if name == "环境光":
                    handle = self.server.scene.add_light_ambient(name, **kwargs)
                else:
                    handle = self.server.scene.add_light_directional(name, **kwargs)
                self._register(label, handle, "light")
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------ 控件/重绘
    def _ensure_controls(self, scene: dsvis.Scene) -> None:
        for key in scene.param_order:
            spec = scene.param_specs.get(key)
            if not spec or key in self.controls:
                continue
            value = float(self.params.get(key, spec["initial"]))
            try:
                if spec["kind"] == "input":
                    handle = self.server.gui.add_number(
                        key, value, min=spec["min"], max=spec["max"], step=spec["step"]
                    )
                else:
                    handle = self.server.gui.add_slider(
                        key, spec["min"], spec["max"], spec["step"], value
                    )
                self.controls[key] = handle
                handle.on_update(lambda *_a, k=key: self._on_param(k))
                if spec.get("animate"):
                    self._add_anim_button(key, spec)
            except Exception as exc:  # noqa: BLE001
                self.error = f"控件 {key} 创建失败：{exc}"

    # ------------------------------------------------------------ 滑块动画
    def _add_anim_button(self, key: str, spec: dict) -> None:
        if key in self._anim:
            return
        try:
            button = self.server.gui.add_button(f"▶ {key}", hint=f"自动播放 {key}")
        except Exception as exc:  # noqa: BLE001
            self.error = f"播放按钮 {key} 创建失败：{exc}"
            return
        state = {"button": button, "stop": threading.Event(), "playing": False,
                 "thread": None}
        self._anim[key] = state

        def on_click(_event=None) -> None:
            if state["playing"]:
                self._stop_anim(key)
            else:
                self._start_anim(key, spec)

        try:
            button.on_click(on_click)
        except Exception as exc:  # noqa: BLE001
            self.error = f"播放按钮 {key} 绑定失败：{exc}"

    def _start_anim(self, key: str, spec: dict) -> None:
        state = self._anim.get(key)
        if not state or state["playing"]:
            return
        state["playing"] = True
        state["stop"].clear()
        try:
            state["button"].label = f"⏸ {key}"
        except Exception:  # noqa: BLE001 - 老版本 Viser 按钮没有可写 label
            pass

        def loop() -> None:
            low, high = float(spec["min"]), float(spec["max"])
            step = float(spec["step"]) or max((high - low) / 200.0, 0.001)
            direction = 1.0
            interval = 1.0 / max(1.0, float(spec.get("speed", 30.0)))
            while not state["stop"].is_set():
                time.sleep(interval)
                with self.lock:
                    cur = float(self.params.get(key, spec["initial"]))
                    nxt = cur + step * direction
                    if nxt > high or nxt < low:
                        if not spec.get("loop", True):
                            break
                        direction = -direction
                        nxt = min(high, max(low, cur + step * direction))
                    self.params[key] = nxt
                    # 同步滑块显示时不重复触发重绘
                    self._anim_updating = True
                    try:
                        self.controls[key].value = nxt
                    except Exception:  # noqa: BLE001
                        pass
                    finally:
                        self._anim_updating = False
                    if self.rebuild_fn is not None:
                        try:
                            self.rebuild_fn(self.code, dict(self.params), self, True)
                        except Exception as exc:  # noqa: BLE001
                            self._rebuild_error(exc)

        thread = threading.Thread(target=loop, daemon=True)
        state["thread"] = thread
        thread.start()

    def _stop_anim(self, key: str) -> None:
        state = self._anim.get(key)
        if not state:
            return
        state["stop"].set()
        state["playing"] = False
        try:
            state["button"].label = f"▶ {key}"
        except Exception:  # noqa: BLE001
            pass

    def _on_param(self, key: str) -> None:
        if self._anim_updating:
            return
        try:
            self.params[key] = float(self.controls[key].value)
        except Exception:  # noqa: BLE001
            return
        if self.rebuild_fn is None:
            return
        try:
            self.rebuild_fn(self.code, dict(self.params), self, True)
        except Exception as exc:  # noqa: BLE001 - 重绘失败写进面板，不让服务崩掉
            self._rebuild_error(exc)

    def _rebuild_error(self, exc: Exception) -> None:
        self.error = f"重绘失败：{exc}"
        try:
            if self.panel is not None:
                self.panel.content = viser_html.error_html(self.error)
        except Exception:  # noqa: BLE001
            pass

    # ------------------------------------------------------------ 几何采样
    def _surface_geometry(self, spec: dict[str, Any]):
        nu, nv = int(spec["nu"]), int(spec["nv"])
        us = np.linspace(float(spec["u"][0]), float(spec["u"][1]), nu + 1)
        vs = np.linspace(float(spec["v"][0]), float(spec["v"][1]), nv + 1)
        verts: list[list[float]] = []
        scalar_values: list[float] = []
        for vv in vs:
            for uu in us:
                try:
                    p = spec["f"](float(uu), float(vv))
                except Exception:  # noqa: BLE001 - 采样越界点兜到原点，不中断整面
                    p = (0.0, 0.0, 0.0)
                verts.append([float(p[0]), float(p[1]), float(p[2])])
                if spec.get("scalar") is not None:
                    try:
                        scalar_values.append(float(spec["scalar"](float(uu), float(vv))))
                    except Exception:  # noqa: BLE001
                        scalar_values.append(0.0)
        vertices = np.asarray(verts, dtype=np.float32)
        quads: list[tuple[int, int, int, int]] = []
        for i in range(nv):
            for j in range(nu):
                a = i * (nu + 1) + j
                quads.append((a, a + 1, a + nu + 2, a + nu + 1))

        bands: dict[int, np.ndarray] = {}
        scalar_on = spec.get("scalar") is not None and bool(scalar_values)
        if scalar_on:
            # Viser 的 mesh 颜色只能是单一 RGB；按标量分档拆成若干色带，
            # 共用顶点、各画各的面，就能得到等高面伪着色。
            values = np.asarray(scalar_values, dtype=np.float64).reshape(-1)
            lo, hi = float(values.min()), float(values.max())
            span = hi - lo or 1.0
            count = 12
            grouped: dict[int, list[int]] = {b: [] for b in range(count)}
            for q, (a, b, c, d) in enumerate(quads):
                t = max(0.0, min(1.0, (float(values[q]) - lo) / span))
                band = min(count - 1, int(t * count))
                grouped[band].extend((a, b, c, a, c, d))
            for band, indices in grouped.items():
                if indices:
                    bands[band] = np.asarray(indices, dtype=np.uint32).reshape(-1, 3)
        else:
            indices: list[int] = []
            for a, b, c, d in quads:
                indices.extend((a, b, c, a, c, d))
            bands[0] = np.asarray(indices, dtype=np.uint32).reshape(-1, 3)

        wire_segs = None
        if spec.get("wire") and float(spec.get("wire_opacity", 0)) > 0:
            step = max(1, int(spec.get("wire_step", 4)))
            segs = []
            for i in range(0, nv + 1, step):
                base = i * (nu + 1)
                for j in range(nu):
                    segs.append([vertices[base + j].tolist(), vertices[base + j + 1].tolist()])
            for j in range(0, nu + 1, step):
                for i in range(nv):
                    segs.append([vertices[i * (nu + 1) + j].tolist(),
                                 vertices[(i + 1) * (nu + 1) + j].tolist()])
            if segs:
                wire_segs = np.asarray(segs, dtype=np.float32)
        return vertices, bands, wire_segs, scalar_on

    def _curve_geometry(self, spec: dict[str, Any]):
        """采样点少时用 Catmull-Rom 平滑，数学曲线不再呈折线锯齿。"""
        pts = np.asarray(spec["points"], dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3:
            pts = pts.reshape(-1, 3)
        pts = pts[np.isfinite(pts).all(axis=1)]
        if len(pts) < 2:
            return "segments", np.zeros((0, 2, 3), dtype=np.float32), False
        span = float(np.max(np.ptp(pts, axis=0))) if len(pts) else 1.0
        closed = bool(np.linalg.norm(pts[0] - pts[-1]) < 1e-5 * max(1.0, span))
        # 采样已经足够密时直接连线段：更贴合原函数，也比重采样 spline 便宜。
        if len(pts) >= 120:
            if closed and not np.allclose(pts[0], pts[-1]):
                pts = np.concatenate((pts, pts[:1]), axis=0)
            segs = np.stack((pts[:-1], pts[1:]), axis=1)
            return "segments", segs.astype(np.float32), False
        if len(pts) < 3:
            segs = np.stack((pts[:-1], pts[1:]), axis=1)
            return "segments", segs.astype(np.float32), False
        if closed:
            pts = pts[:-1]
        if len(pts) < 3:
            segs = np.stack((pts[:-1], pts[1:]), axis=1)
            return "segments", segs.astype(np.float32), False
        return "spline", pts, closed

    # ------------------------------------------------------------ 图元提交
    def _add_surface(self, spec: dict[str, Any], index: int, wanted: set[str]) -> None:
        vertices, bands, wire_segs, scalar_on = self._surface_geometry(spec)
        color: Any = dsvis.rgb(spec["color"])
        name = spec.get("name") or "曲面"
        opacity = max(0.05, min(1.0, float(spec["opacity"])))

        def _mesh(label: str, indices: np.ndarray, rgb: Any, band: int | None) -> None:
            handle = self._node_map.get(label)
            if handle is not None and self._node_kinds.get(label) == "mesh":
                try:
                    handle.vertices = vertices
                    handle.faces = indices
                    handle.color = rgb
                    handle.opacity = opacity
                    wanted.add(label)
                    return
                except Exception:  # noqa: BLE001 - 点数变化时重建这个节点
                    self._unregister(label)
            band_color = dsvis.rgb(dsplot.cmap((band + 0.5) / 12, spec.get("cmap") or "viridis")) \
                if band is not None else rgb
            handle = self.server.scene.add_mesh_simple(
                label, vertices, indices, color=band_color, opacity=opacity,
                side="double", flat_shading=False, cast_shadow=False,
            )
            self._register(label, handle, "mesh")
            wanted.add(label)

        for band, indices in bands.items():
            label = f"{name} {index} 色带{band + 1}" if scalar_on else f"{name} {index}"
            _mesh(label, indices, color, band if scalar_on else None)

        wire_label = name + " 网格"
        if wire_segs is not None:
            wire_color = dsvis.rgb(spec.get("wire_color") or (120, 138, 155))
            handle = self._node_map.get(wire_label)
            if handle is not None and self._node_kinds.get(wire_label) == "segments":
                try:
                    handle.points = wire_segs
                    handle.colors = np.asarray(wire_color, dtype=np.uint8)
                    wanted.add(wire_label)
                    return
                except Exception:  # noqa: BLE001
                    self._unregister(wire_label)
            self._register(wire_label, self.server.scene.add_line_segments(
                wire_label, wire_segs, colors=wire_color, thickness=0.7,
                thickness_units="screen",
            ), "segments")
            wanted.add(wire_label)
        else:
            if wire_label in self._node_map:
                self._unregister(wire_label)

    def _add_curve(self, spec: dict[str, Any], index: int, wanted: set[str]) -> None:
        kind, data, closed = self._curve_geometry(spec)
        label = f"{spec.get('name') or '曲线'} {index}"
        color = dsvis.rgb(spec["color"])
        width = max(0.8, float(spec["width"]))
        handle = self._node_map.get(label)
        if handle is not None and self._node_kinds.get(label) == kind:
            try:
                handle.points = data
                if kind == "spline":
                    handle.closed = closed
                    handle.color = color
                    handle.thickness = width
                else:
                    handle.colors = np.asarray(color, dtype=np.uint8)
                    handle.thickness = width
                wanted.add(label)
                return
            except Exception:  # noqa: BLE001
                self._unregister(label)
        if kind == "spline":
            handle = self.server.scene.add_spline_catmull_rom(
                label, data, curve_type="centripetal", closed=closed,
                thickness=width, thickness_units="screen", color=color,
                segments=max(64, min(1200, len(data) * 8)),
            )
        else:
            handle = self.server.scene.add_line_segments(
                label, data, colors=color, thickness=width, thickness_units="screen",
            )
        self._register(label, handle, kind)
        wanted.add(label)

    def _add_points(self, spec: dict[str, Any], index: int, wanted: set[str]) -> None:
        pts = np.asarray(spec["points"], dtype=np.float32)
        if pts.ndim != 2 or pts.shape[1] != 3:
            pts = pts.reshape(-1, 3)
        pts = pts[np.isfinite(pts).all(axis=1)]
        label = f"{spec.get('name') or '点'} {index}"
        color = np.asarray(dsvis.rgb(spec["color"]), dtype=np.uint8)
        size = float(spec["size"])
        handle = self._node_map.get(label)
        if handle is not None and self._node_kinds.get(label) == "points":
            try:
                handle.points = pts
                handle.colors = color
                handle.point_size = size
                wanted.add(label)
                return
            except Exception:  # noqa: BLE001
                self._unregister(label)
        try:
            handle = self.server.scene.add_point_cloud(
                label, pts, colors=color, point_size=size,
            )
            self._register(label, handle, "points")
            wanted.add(label)
        except Exception:  # noqa: BLE001 - 老版本签名差异
            pass

    def _add_draggables(self, scene: dsvis.Scene, wanted: set[str]) -> None:
        """鼠标可直接拖动的点：Viser 原生 on_drag 给出相机平面上的世界坐标。

        手柄只在首次创建；之后只改 position。中途 remove 会让 Viser 立刻发 end，
        手势被掐断，这是之前"拖起来一顿一顿甚至拖不动"的根因。
        """
        for i, spec in enumerate(scene.draggables):
            name = str(spec.get("name") or f"P{i + 1}")
            pos = tuple(float(c) for c in spec["position"])
            r = max(0.02, float(spec.get("size", 0.12)))
            plane = str(spec.get("plane") or "auto").lower()
            label = f"拖动 {name} {i + 1}"
            handle = self._drag_handles.get(name)
            if handle is None:
                verts, faces = _sphere_mesh(r, 10, 7)
                handle = self.server.scene.add_mesh_simple(
                    label,
                    np.asarray(verts, dtype=np.float32),
                    np.asarray(faces, dtype=np.uint32),
                    color=dsvis.rgb(spec.get("color", (230, 90, 70))),
                    opacity=0.95,
                    position=pos,
                )
                self._register(label, handle, "drag")
                self._drag_handles[name] = handle

                def on_drag(event, key=name, h=handle, p=plane, seed=pos) -> None:
                    base_key = "__drag__" + key
                    if event.phase == "start":
                        cur = tuple(
                            float(self.params.get(base_key + "." + a, seed[k]))
                            for k, a in enumerate("xyz")
                        )
                        hit = tuple(float(c) for c in event.end_position)
                        self._drag_offsets[key] = tuple(cur[k] - hit[k] for k in range(3))
                        h.opacity = 1.0
                        return
                    off = self._drag_offsets.get(key, (0.0, 0.0, 0.0))
                    hit = tuple(float(c) for c in event.end_position)
                    x, y, z = (hit[k] + off[k] for k in range(3))
                    # 固定平面时保留原来的法向坐标，抓取瞬间不会跳。
                    if p in ("xy", "x2d"):
                        z = float(self.params.get(base_key + ".z", seed[2]))
                    elif p in ("xz", "x3d"):
                        y = float(self.params.get(base_key + ".y", seed[1]))
                    elif p in ("yz",):
                        x = float(self.params.get(base_key + ".x", seed[0]))
                    # 几何画板式约束：把鼠标位置投到模型指定的曲线/曲面/格点上。
                    # 取 render 时更新的最新投影函数，保证代码重跑后约束跟着变。
                    fn = self._constraints.get(key)
                    if fn is not None:
                        try:
                            projected = fn(x, y, z)
                            if projected is not None:
                                x, y, z = (float(c) for c in projected[:3])
                        except Exception:  # noqa: BLE001 - 约束算式出错就退回自由拖动
                            pass
                    for axis, value in zip("xyz", (x, y, z)):
                        self.params[base_key + "." + axis] = value
                    self.params[base_key] = x
                    try:
                        h.position = (x, y, z)
                    except Exception:  # noqa: BLE001
                        pass
                    if event.phase == "end":
                        h.opacity = 0.95
                        self._drag_offsets.pop(key, None)
                    if self.rebuild_fn is not None:
                        try:
                            self.rebuild_fn(self.code, dict(self.params), self, True)
                        except Exception as exc:  # noqa: BLE001
                            self._rebuild_error(exc)

                try:
                    handle.on_drag(on_drag)
                except Exception as exc:  # noqa: BLE001
                    self.error = f"拖动点 {name} 绑定失败：{exc}"
                if spec.get("clickable"):
                    def on_click(_event, key=name) -> None:
                        # 思维导图式分支开合：翻转状态后让模型代码重跑，
                        # 画哪些子节点完全由 dv.toggled(name) 决定。
                        click_key = "__click__" + key
                        self.params[click_key] = (
                            0.0 if float(self.params.get(click_key, 0.0)) >= 0.5 else 1.0
                        )
                        if self.rebuild_fn is not None:
                            try:
                                self.rebuild_fn(self.code, dict(self.params), self, True)
                            except Exception as exc:  # noqa: BLE001
                                self._rebuild_error(exc)

                    try:
                        handle.on_click(on_click)
                    except Exception as exc:  # noqa: BLE001
                        self.error = f"节点 {name} 点击绑定失败：{exc}"
            else:
                try:
                    handle.position = pos
                except Exception:  # noqa: BLE001
                    pass
            wanted.add(label)

    # ------------------------------------------------------------ 轨迹 / locus
    def _collect_tracks(self, scene: dsvis.Scene) -> list[dict]:
        """记录被追踪点扫过的位置，转成普通曲线交给现有渲染路径。"""
        live: set[str] = set()
        for spec in scene.tracks:
            name = str(spec.get("name") or "")
            if not name:
                continue
            live.add(name)
            pos = spec.get("position")
            if pos is None:
                base = "__drag__" + name
                vals: list[float] = []
                for axis in "xyz":
                    value = self.params.get(base + "." + axis)
                    if value is None:
                        break
                    vals.append(float(value))
                if len(vals) < 3:
                    continue
                point = tuple(vals)
            else:
                point = tuple(float(c) for c in pos)
            buf = self._tracks.setdefault(name, [])
            if buf and math.dist(buf[-1], point) < float(spec.get("min_step", 0.006)):
                continue
            buf.append(point)
            cap = int(spec.get("max_points", 400))
            if len(buf) > cap:
                del buf[:-cap]
        for name in list(self._tracks):
            if name not in live:
                self._tracks.pop(name, None)
        out: list[dict] = []
        for spec in scene.tracks:
            name = str(spec.get("name") or "")
            points = self._tracks.get(name, [])
            if len(points) >= 2:
                out.append({
                    "points": points, "color": spec.get("color", (90, 130, 180)),
                    "width": float(spec.get("width", 1.8)),
                    "name": "轨迹 " + name, "_track": True,
                })
        return out

    def _add_node_labels(self, scene: dsvis.Scene, wanted: set[str]) -> None:
        """贴在场景里的文字（思维导图节点名等），增量更新不重建。"""
        for i, spec in enumerate(scene.node_labels):
            label = f"__text:{i + 1}"
            pos = spec.get("position") or (0.0, 0.0, 0.0)
            handle = self._node_map.get(label)
            if handle is None:
                try:
                    handle = self.server.scene.add_label(
                        label, str(spec.get("text") or ""),
                        position=pos,
                        font_size_mode="screen",
                        font_screen_scale=float(spec.get("size", 1.0)),
                        anchor=str(spec.get("anchor") or "center-center"),
                        depth_test=False,
                    )
                    self._register(label, handle, "text")
                except Exception as exc:  # noqa: BLE001
                    self.error = f"文字标签创建失败：{exc}"
                    continue
            else:
                try:
                    handle.text = str(spec.get("text") or "")
                    handle.position = pos
                except Exception:  # noqa: BLE001
                    pass
            wanted.add(label)

    def _update_panel(self, scene: dsvis.Scene, *, force: bool = False) -> None:
        rows: list[tuple[str, str]] = [("dv-cap", scene.caption or "交互几何视图")]
        for line in scene.panel:
            rows.append(("dv-row", line))
        for i, item in enumerate(scene.surfaces):
            rows.append(("dv-legend", f"{item.get('name') or '曲面'} {i + 1}：半透明实体曲面"))
        seen_curves = set()
        for item in scene.curves:
            curve_name = str(item.get("name") or "曲线")
            if curve_name not in seen_curves:
                seen_curves.add(curve_name)
                rows.append(("dv-legend", curve_name))
        for item in scene.labels:
            rows.append(("dv-legend", item["text"]))
        if self.error:
            rows.append(("dv-note", self.error))
        html_text = viser_html.panel_html(rows, height=max(96, min(340, 62 + 19 * len(rows))))
        if html_text == self._panel_html:
            return
        # 面板是 iframe，每帧换 content 会重载 KaTeX，拖动时限制到 ~5Hz。
        now = time.monotonic()
        if not force and now - self._panel_ts < 0.2:
            return
        try:
            if self.panel is None:
                self.panel = self.server.gui.add_html(html_text)
            else:
                self.panel.content = html_text
            self._panel_html = html_text
            self._panel_ts = now
        except Exception as exc:  # noqa: BLE001
            self.error = f"标注面板失败：{exc}"

    def _prune(self, wanted: set[str]) -> None:
        for label in list(self._node_map):
            if label not in wanted and label not in _STATIC_LABELS:
                self._unregister(label)

    # ------------------------------------------------------------ 渲染入口
    def render(self, scene: dsvis.Scene, *, quick: bool = False) -> None:
        with self.lock:
            # 约束与轨迹要在 quick/full 两条路径上都生效
            self._constraints = {
                str(s.get("name") or ""): s.get("constrain")
                for s in scene.draggables
            }
            tracks = self._collect_tracks(scene)
            if tracks or any(c.get("_track") for c in scene.curves):
                scene.curves = [c for c in scene.curves if not c.get("_track")] + tracks
            if quick and self._node_map:
                wanted: set[str] = set()
                for i, spec in enumerate(scene.surfaces):
                    self._add_surface(spec, i + 1, wanted)
                for i, spec in enumerate(scene.curves):
                    self._add_curve(spec, i + 1, wanted)
                for i, spec in enumerate(scene.points):
                    self._add_points(spec, i + 1, wanted)
                self._add_node_labels(scene, wanted)
                self._add_draggables(scene, wanted)
                self._prune(wanted)
                self._ensure_controls(scene)
                self._update_panel(scene)
                self.server.flush()
                return
            self._clear()
            self._set_camera(scene.view, scene.mode)
            self._lights()
            if scene.grid:
                try:
                    node = self.server.scene.add_grid(
                        "参考网格", width=8.0, height=8.0,
                        plane="xy", cell_size=0.5,
                        cell_color=(226, 231, 239),
                        section_color=(198, 206, 217),
                        plane_opacity=0.0,
                    )
                    self._register("__grid", node, "grid")
                except Exception:  # noqa: BLE001
                    pass
            wanted = set()
            for i, spec in enumerate(scene.surfaces):
                self._add_surface(spec, i + 1, wanted)
            for i, spec in enumerate(scene.curves):
                self._add_curve(spec, i + 1, wanted)
            for i, spec in enumerate(scene.points):
                self._add_points(spec, i + 1, wanted)
            self._add_node_labels(scene, wanted)
            self._add_draggables(scene, wanted)
            self._ensure_controls(scene)
            self._update_panel(scene, force=True)
            self.server.flush()

    def close(self) -> None:
        for key in list(self._anim):
            self._stop_anim(key)
        try:
            self.server.stop()
        except Exception:  # noqa: BLE001
            pass


def get_figure(code: str, caption: str, params: dict[str, Any] | None = None) -> ViserFigure:
    """按代码+图注复用服务：重启后恢复历史消息时不会再开一批端口。"""
    key = figure_key(code, caption)
    with _REGISTRY_LOCK:
        fig = _FIGURES.get(key)
        if fig is None:
            fig = ViserFigure(key, code, caption, params)
            _FIGURES[key] = fig
        return fig


def close_all() -> None:
    with _REGISTRY_LOCK:
        for fig in list(_FIGURES.values()):
            fig.close()
        _FIGURES.clear()


atexit.register(close_all)
