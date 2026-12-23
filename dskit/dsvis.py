"""通用交互几何场景 API（python_viser 工具给模型用的门面）。

和 dsplot 一样，这里只有**通用图元**——曲面、折线、点、标注、参数，
没有任何"某类图专用模板"。模型自己算坐标、自己决定怎么组合。

场景先被收集成纯 Python 描述，再由 viser_channel 提交给 Viser 渲染，
因此参数滑块改变时可以拿新参数重跑同一段代码、即时重建场景。
"""

from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, Sequence


@dataclass
class Scene:
    mode: str = "3d"
    caption: str = ""
    grid: bool = True
    view: dict[str, float] = field(default_factory=lambda: {"azim": -60.0, "elev": 20.0, "dist": 7.0})
    surfaces: list[dict] = field(default_factory=list)
    curves: list[dict] = field(default_factory=list)
    points: list[dict] = field(default_factory=list)
    labels: list[dict] = field(default_factory=list)
    node_labels: list[dict] = field(default_factory=list)
    panel: list[str] = field(default_factory=list)
    param_specs: dict[str, dict] = field(default_factory=dict)
    param_order: list[str] = field(default_factory=list)
    draggables: list[dict] = field(default_factory=list)
    tracks: list[dict] = field(default_factory=list)
    shown: bool = False


_current: Scene | None = None
_param_values: dict[str, float] = {}
_lock = threading.RLock()


# ---------------------------------------------------------------- 生命周期
def reset(params: dict[str, Any] | None = None) -> None:
    """开始一段新的场景描述；params 是滑块/输入框当前值。"""
    global _current, _param_values
    with _lock:
        _current = Scene()
        _param_values = {}
        for key, value in (params or {}).items():
            try:
                _param_values[str(key)] = float(value)
            except (TypeError, ValueError):
                pass


def current() -> Scene:
    """取当前场景（执行器内部用）。"""
    global _current
    with _lock:
        if _current is None:
            _current = Scene()
        return _current


def set_params(params: dict[str, Any]) -> None:
    """执行器在重跑代码前注入当前参数值。"""
    with _lock:
        _param_values.clear()
        for key, value in (params or {}).items():
            try:
                _param_values[str(key)] = float(value)
            except (TypeError, ValueError):
                pass


def param_values() -> dict[str, float]:
    with _lock:
        return dict(_param_values)


def canvas(mode: str = "3d", caption: str = "", *, grid: bool = True) -> None:
    """声明画布。mode 为 '3d' 或 '2d'；caption 是图注（支持 $...$）。"""
    sc = current()
    sc.mode = "2d" if str(mode).lower().startswith("2") else "3d"
    sc.caption = str(caption or "")
    sc.grid = bool(grid)


def view(azim: float = -60.0, elev: float = 20.0, dist: float = 7.0) -> None:
    """设置初始视角（方位角/仰角为角度）。"""
    sc = current()
    sc.view = {"azim": float(azim), "elev": float(elev), "dist": float(dist)}


def show() -> Scene:
    """提交场景。必须调用。"""
    sc = current()
    sc.shown = True
    return sc


# ---------------------------------------------------------------- 参数控件
def param(
    label: str,
    initial: float,
    low: float | None = None,
    high: float | None = None,
    step: float | None = None,
    *,
    kind: str = "slider",
    animate: bool = False,
    speed: float = 30.0,
    loop: bool = True,
) -> float:
    """声明一个可调参数并立即返回它当前的值。

    滑块或输入框由界面自动生成；参数改变时整段代码会用新值重跑。
    animate=True 给滑块加播放/暂停按钮，按 step 自动往复播放（speed 为每秒步数）。
    """
    key = str(label)
    initial = float(initial)
    low = None if low is None else float(low)
    high = None if high is None else float(high)
    step = None if step is None else float(step)
    sc = current()
    with _lock:
        if key not in sc.param_specs:
            if low is None or high is None:
                span = max(1.0, abs(initial) * 2.0)
                low = initial - span if low is None else low
                high = initial + span if high is None else high
            if step is None:
                step = max((high - low) / 200.0, 0.001)
            sc.param_specs[key] = {
                "label": key, "initial": initial, "min": low, "max": high,
                "step": step, "kind": "input" if str(kind).startswith("in") else "slider",
                "animate": bool(animate), "speed": max(1.0, min(120.0, float(speed))),
                "loop": bool(loop),
            }
            sc.param_order.append(key)
        if key not in _param_values:
            _param_values[key] = initial
        return _param_values[key]


# ---------------------------------------------------------------- 场景图元
def surface(
    f: Callable[[float, float], Sequence[float]],
    u: tuple[float, float],
    v: tuple[float, float],
    *,
    nu: int = 32,
    nv: int = 64,
    color: Any = (150, 175, 200),
    opacity: float = 0.42,
    wire: bool = True,
    wire_color: Any = (120, 138, 155),
    wire_opacity: float = 0.16,
    wire_step: int = 4,
    scalar: Callable[[float, float], float] | None = None,
    cmap: str = "",
    name: str = "曲面",
) -> None:
    """参数曲面 f(u,v) -> (x,y,z)。网格/光照/透明度交给渲染器。"""
    sc = current()
    sc.surfaces.append({
        "f": f, "u": tuple(u), "v": tuple(v), "nu": max(2, int(nu)), "nv": max(2, int(nv)),
        "color": color, "opacity": float(opacity), "wire": bool(wire),
        "wire_color": wire_color, "wire_opacity": float(wire_opacity),
        "wire_step": max(1, int(wire_step)), "scalar": scalar, "cmap": str(cmap or ""),
        "name": str(name),
    })


def curve3d(points: Iterable[Sequence[float]], *, color: Any = (232, 108, 62),
            width: float = 2.4, name: str = "特征曲线") -> None:
    """一整条 3D 折线。特征曲线要按自身参数方程独立采样后一次交给它。"""
    sc = current()
    pts = [tuple(float(c) for c in p) for p in points]
    if len(pts) >= 2:
        sc.curves.append({"points": pts, "color": color, "width": float(width), "name": str(name)})


def points3d(points: Iterable[Sequence[float]], *, color: Any = (60, 70, 85),
             size: float = 0.035, name: str = "点") -> None:
    sc = current()
    pts = [tuple(float(c) for c in p) for p in points]
    if pts:
        sc.points.append({"points": pts, "color": color, "size": float(size), "name": str(name)})


def line2d(points: Iterable[Sequence[float]], *, color: Any = (70, 90, 120),
           width: float = 2.0, name: str = "曲线") -> None:
    """2D 模式下的折线（铺在 z=0 平面）。"""
    sc = current()
    pts = [(float(p[0]), float(p[1]), 0.0) for p in points]
    if len(pts) >= 2:
        sc.curves.append({"points": pts, "color": color, "width": float(width), "name": str(name)})


def plot2d(f: Callable[[float], float], x0: float, x1: float, *, n: int = 300,
           color: Any = (70, 90, 120), width: float = 2.0, name: str = "函数曲线") -> None:
    """通用 2D 函数采样器：x 在 [x0,x1] 上均匀取 n 点。"""
    n = max(8, min(4000, int(n)))
    pts = []
    for i in range(n + 1):
        x = float(x0) + (float(x1) - float(x0)) * i / n
        try:
            y = float(f(x))
        except (ValueError, ZeroDivisionError, OverflowError):
            continue
        if math.isfinite(y):
            pts.append((x, y, 0.0))
    curve_points = [(p[0], p[1]) for p in pts]
    line2d(curve_points, color=color, width=width, name=name)


def drag_point(
    position: Sequence[float],
    *,
    name: str = "P",
    color: Any = (230, 90, 70),
    size: float = 0.12,
    plane: str = "auto",
    constrain: Callable[[float, float, float], Sequence[float]] | None = None,
    clickable: bool = False,
    **_extra: Any,
) -> None:
    """放一个可用鼠标直接拖动的 3D 点。

    拖动后，模型代码用 dv.dragged(name) 读到新的世界坐标 (x,y,z)，
    场景随即用新坐标重跑重绘——跟滑块走同一条链路，模型自己决定怎么用它。
    plane: auto 用相机对齐平面；xy/xz/yz 固定平面。

    constrain 是几何画板式的「点在线上/圆上」约束：给一个投影函数
    lambda x,y,z -> (x',y',z')，拖动时先把鼠标位置投到目标对象上，
    点始终留在曲线/曲面/格点上。投影公式由模型按题目自己写，没有预设约束类型。

    clickable=True 让节点可以点一下切换开/合（思维导图的分支展开）：
    状态存在 dv.toggled(name) 里，代码重跑时自己决定要不要画它的子树。
    """
    sc = current()
    key = str(name)
    pos = tuple(float(c) for c in position)
    # 拖拽后的坐标存在参数表里（前缀区分于普通滑块），重跑时 dv.dragged 读取
    _param_values.setdefault("__drag__" + key, pos[0])
    for i, axis in enumerate("xyz"):
        _param_values.setdefault("__drag__" + key + "." + axis, pos[i])
    sc.draggables.append({
        "position": pos, "name": key, "color": color,
        "size": float(size), "plane": str(plane), "constrain": constrain,
        "clickable": bool(clickable),
    })


def track(
    name: str,
    position: Sequence[float] | None = None,
    *,
    max_points: int = 400,
    color: Any = (90, 130, 180),
    width: float = 1.8,
    min_step: float = 0.006,
) -> None:
    """记录某个点在拖动/调参时扫过的路径，并自动画成一条淡轨迹。

    name 对应 drag_point 的名字时，直接读取它的当前位置；也可以传 position
    追踪模型自己算出来的任意点。轨迹是几何画板的 locus/trace，用来看包络、
    运动路径、参数族扫过的区域。max_points 控制内存与性能。
    """
    sc = current()
    sc.tracks.append({
        "name": str(name),
        "position": None if position is None else tuple(float(c) for c in position),
        "max_points": max(8, min(4000, int(max_points))),
        "color": color, "width": float(width),
        "min_step": max(0.0, float(min_step)),
    })


def dragged(name: str, default: Sequence[float] = (0.0, 0.0, 0.0)) -> tuple[float, float, float]:
    """读取可拖动点当前的世界坐标；首次运行（尚未拖过）用 default 作为初值。

    用法：P = dv.dragged('P', default=(1.6, 0.8, 0))，然后 dv.drag_point(P, name='P')。
    拖拽后重跑时这里读到的是新坐标，整个画面跟着更新。
    """
    key = "__drag__" + str(name)
    base = tuple(float(c) for c in default)
    for i, axis in enumerate("xyz"):
        k = key + "." + axis
        if k not in _param_values:
            _param_values[k] = base[i]
    return tuple(float(_param_values[key + "." + axis]) for axis in "xyz")


def toggled(name: str, default: bool = True) -> bool:
    """读可点击节点的开/合状态（与 drag_point(clickable=True) 配套）。

    点一下节点会翻转这个状态并让整段代码重跑；用 if dv.toggled('A') 决定
    是否画出 A 的子节点、子连线，就能做出思维导图的分支展开/收起。
    """
    key = "__click__" + str(name)
    with _lock:
        if key not in _param_values:
            _param_values[key] = 1.0 if default else 0.0
        return float(_param_values[key]) >= 0.5


def text(value: str, position: Sequence[float], *, size: float = 1.0,
         anchor: str = "center-center", color: Any = "", **_extra: Any) -> None:
    """贴在场景里的纯文字标签（思维导图节点名、点名、图例）。

    与 dv.label 不同：label 走下方 KaTeX 标注栏，text 直接显示在图上某个位置。
    公式仍用 dv.label 写 $...$；这里放结点名一类的短文本。
    color 接受 '#rrggbb'/(r,g,b)：Viser 原生标签用固定描边色，节点配色请写在
    drag_point 的 color 上；这里收下参数只为兼容生成代码，不会报错。
    """
    current().node_labels.append({
        "text": str(value),
        "position": tuple(float(c) for c in position),
        "size": max(0.4, min(4.0, float(size))),
        "anchor": str(anchor or "center-center"),
        "color": color,
    })


def label(text: str, position: Sequence[float] | None = None, *, color: Any = "") -> None:
    """KaTeX 标注。文字写成 $...$，会排版后显示在画面标注栏。"""
    pos = None if position is None else tuple(float(c) for c in position)
    current().labels.append({"text": str(text), "position": pos, "color": color})


def panel(text: str) -> None:
    """往标注栏加一行（支持 $...$ 与换行），用来放公式、图例说明。"""
    current().panel.append(str(text))


# ---------------------------------------------------------------- 颜色工具
def rgb(color: Any) -> tuple[int, int, int]:
    """把 '#rrggbb' / (r,g,b) / 0~1 的颜色统一成 0~255 三元组。"""
    if isinstance(color, str):
        s = color.strip().lstrip("#")
        if len(s) == 3:
            s = "".join(c * 2 for c in s)
        if len(s) == 6:
            try:
                return tuple(int(s[i:i + 2], 16) for i in (0, 2, 4))  # type: ignore[return-value]
            except ValueError:
                pass
        return (120, 140, 160)
    vals = list(color)
    if len(vals) < 3:
        return (120, 140, 160)
    out = []
    for x in vals[:3]:
        x = float(x)
        out.append(int(round(x * 255)) if x <= 1.0 else int(round(x)))
    return tuple(max(0, min(255, c)) for c in out)  # type: ignore[return-value]
