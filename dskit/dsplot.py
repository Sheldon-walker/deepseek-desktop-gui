"""纯 Python 的 SVG 绘图库（供 python_plot 工具在受限环境里调用）。

为什么不用 matplotlib：
1. 本项目的发行版是 PyInstaller onefile，进程里没有可用的外部 Python 解释器，
   子进程跑 matplotlib 在冻结包里不可行；把 matplotlib+numpy 打进包会让体积翻三倍。
2. matplotlib 的图片是位图，深色模式要重绘、缩放会糊；SVG 直接跟着主题走、
   缩放不糊，还能复用对话里已有的图表卡片（缩放/平移/全屏/导出）。

坐标系是真的按数据坐标画，几何图（圆、角、垂足标记）不会被拉伸，
这正好补上 mermaid 画不了精确几何图的短板。

约定：只依赖标准库 math；输出不含脚本、不含外部引用，颜色/文本都做转义。
"""

from __future__ import annotations

import math
import re
from typing import Callable, Iterable, Sequence

__all__ = [
    # 画布与图元：想让模型自己算坐标画图，就用这一层
    "canvas", "figure", "path", "polyline", "line", "arrow", "polygon", "rect",
    "ellipse", "circle", "arc", "dot", "point", "text", "annotate", "angle",
    # 数据图（有轴、有刻度、有统计语义时用）
    "plot", "scatter", "bar", "hline", "vline", "fplot",
    # 图论
    "graph", "badge",
    # 装饰与范围
    "title", "xlabel", "ylabel", "xlim", "ylim", "grid", "legend", "equal", "axis",
    "axes", "show_axes", "caption", "set_pending_caption",
    # 工具
    "project", "proj3", "curve3d", "surface3d", "mix", "shade", "cmap", "take_warnings", "show", "savefig", "svg", "reset",
]

W_DEFAULT = 640
H_DEFAULT = 420
ACCENT = "#4d6bfe"
_SERIES_COLORS = ["#4d6bfe", "#e5484d", "#16a34a", "#d97706", "#7c3aed", "#0891b2", "#db2777"]

_OUTPUT: list[str] = []
_WARN: list[str] = []
_CUR: "Figure | None" = None
_PENDING_CAPTION = ""


# --------------------------------------------------------------------------- 工具函数
def _pair(item) -> tuple[float, float] | None:
    """从坐标项里取 (x, y)。允许带额外分量（如 (x, y, depth)），
    不再因为多一个深度值就把整个面片丢掉 —— 那会静默画出空图。"""
    try:
        x, y = item[0], item[1]
    except (TypeError, IndexError, KeyError):
        return None
    if not (_finite(x) and _finite(y)):
        return None
    return float(x), float(y)


def _warn(msg: str) -> None:
    """收集"画不出来"的原因，最后回给模型看，别让失败悄无声息。"""
    if msg not in _WARN:
        _WARN.append(msg)


def _num(v: float) -> str:
    """数字转 SVG 属性：去掉多余的 .0，限制精度，避免科学计数法过长。"""
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "0"
    if not math.isfinite(f):
        return "0"
    if abs(f) < 1e-9:
        f = 0.0
    s = f"{f:.3f}".rstrip("0").rstrip(".")
    return s or "0"


def _fmt_tick(v: float) -> str:
    if abs(v) < 1e-9:
        return "0"
    av = abs(v)
    if av >= 1e6 or av < 1e-4:
        s = f"{v:.2e}"
        mant, exp = s.split("e")
        mant = mant.rstrip("0").rstrip(".")
        return f"{mant}e{int(exp)}"
    s = f"{v:.4f}".rstrip("0").rstrip(".")
    return s or "0"


def _esc(s: object) -> str:
    return (
        str(s)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
        .replace("'", "&#39;")
    )


def _color(c: str, fallback: str = "currentColor") -> str:
    """颜色白名单：只保留十六进制 / 关键字 / rgb() 这类安全字符，杜绝属性注入。"""
    s = str(c or "").strip()
    if not s:
        return fallback
    if len(s) > 40:
        return fallback
    ok = all(ch.isalnum() or ch in "#(),.% -" for ch in s)
    return s if ok else fallback


def _dash(d) -> str:
    if not d:
        return ""
    s = str(d).strip()
    if not all(ch.isdigit() or ch in " .," for ch in s):
        return ""
    return f' stroke-dasharray="{s}"'


# 文本里的理工科写法：希腊字母、常用符号。图里到处是 α、Σ、≤、∂，
# 让模型直接写 \alpha 比让它在 prompt 里背 Unicode 码位靠谱得多。
_SYMBOLS = {
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ", "epsilon": "ε",
    "varepsilon": "ε", "zeta": "ζ", "eta": "η", "theta": "θ", "vartheta": "ϑ",
    "iota": "ι", "kappa": "κ", "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "rho": "ρ", "sigma": "σ", "tau": "τ", "upsilon": "υ", "phi": "φ",
    "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ", "Xi": "Ξ",
    "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ", "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    "circ": "∘", "cdot": "·", "times": "×", "div": "÷", "pm": "±", "mp": "∓",
    "le": "≤", "leq": "≤", "ge": "≥", "geq": "≥", "ne": "≠", "neq": "≠",
    "approx": "≈", "equiv": "≡", "infty": "∞", "propto": "∝",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "Rightarrow": "⇒",
    "leftrightarrow": "↔", "degree": "°", "angle": "∠", "triangle": "△",
    "parallel": "∥", "perp": "⊥", "sum": "∑", "prod": "∏", "int": "∫",
    "partial": "∂", "nabla": "∇", "sqrt": "√", "in": "∈", "notin": "∉",
    "subset": "⊂", "supset": "⊃", "cup": "∪", "cap": "∩", "emptyset": "∅",
    "forall": "∀", "exists": "∃", "therefore": "∴", "because": "∵",
    "prime": "′", "ldots": "…", "cdots": "⋯",
    # 函数名带尾随空格，否则 2\\sin t 会粘成 "2sint"
    "sin": "sin ", "cos": "cos ", "tan": "tan ", "cot": "cot ",
    "sec": "sec ", "arcsin": "arcsin ", "arccos": "arccos ", "arctan": "arctan ",
    "log": "log ", "ln": "ln ", "lg": "lg ", "exp": "exp ",
    "lim": "lim ", "max": "max ", "min": "min ", "det": "det ",
    # 间距/转义：图里裸写 \quad、\, 很常见，别把命令名原样印出来
    "quad": "  ", "qquad": "    ", ",": " ", ";": " ", ":": " ", "!": "",
    "%": "%", "_": "_", "&": "&", "#": "#", "{": "{", "}": "}",
}


def _parse_rich(s: str) -> list[tuple[str, int]]:
    """把 'F_1 = m a^2'、'\\alpha'、'H_2O' 拆成 [(文本, 0/1/-1)]，1 上标 -1 下标。"""
    out: list[tuple[str, int]] = []
    buf = ""
    i, n = 0, len(str(s))

    def flush() -> None:
        nonlocal buf
        if buf:
            out.append((buf, 0))
            buf = ""

    text = str(s)
    while i < n:
        ch = text[i]
        if ch == "\\" and i + 1 < n:
            j = i + 1
            while j < n and (text[j].isalpha()):
                j += 1
            name = text[i + 1:j]
            if not name:
                # \, \; \! 这类间距命令没有字母名，按符号表处理（不能把逗号印出来）
                ch2 = text[i + 1]
                buf += _SYMBOLS.get(ch2, ch2)
                i += 2
                continue
            def _sym(seg: str) -> str:
                """把分组里的 \\cmd 也换掉：\\frac{a}{b}→a/b、\\pi→π。"""
                seg = re.sub(r"\\(?:d?t?frac)\{([^{}]*)\}\{([^{}]*)\}", r"\1/\2", seg)
                seg = re.sub(r"\\sqrt\{([^{}]*)\}", r"√(\1)", seg)
                return re.sub(r"\\([A-Za-z]+)", lambda m: _SYMBOLS.get(m.group(1), m.group(1)), seg)

            def _group(pos: int) -> tuple[str, int]:
                """读一个 {...} 分组，返回 (内容, 结束位置)。"""
                if pos < n and text[pos] == "{":
                    depth, k = 0, pos
                    while k < n:
                        if text[k] == "{":
                            depth += 1
                        elif text[k] == "}":
                            depth -= 1
                            if depth == 0:
                                break
                        k += 1
                    return text[pos + 1:k], min(n, k + 1)
                return (text[pos] if pos < n else ""), min(n, pos + 1)

            if name == "vec":
                body, nxt = _group(j)
                buf += body + "\u20d7"
                i = nxt
                continue
            if name in ("frac", "dfrac", "tfrac"):
                # 没有 $ 时也得像回事：rac{a}{b} → a/b
                num, nxt = _group(j)
                den, nxt = _group(nxt)
                buf += f"{_sym(num)}/{_sym(den)}"
                i = nxt
                continue
            if name == "sqrt":
                body, nxt = _group(j)
                body = _sym(body)
                buf += "√" + (body if len(body) <= 1 else f"({body})")
                i = nxt
                continue
            if name in ("text", "mathrm", "mathbf", "mathit", "operatorname"):
                body, nxt = _group(j)
                buf += _sym(body)
                i = nxt
                continue
            if name in ("left", "right", "big", "Big"):
                i = j
                continue
            buf += _SYMBOLS.get(name, name)
            i = j
            continue
        if ch in "^_" and i + 1 < n:
            flush()
            mode = 1 if ch == "^" else -1
            j = i + 1
            if text[j] == "\\":
                # ^\circ / ^\prime 这类：上标是一个命令而不是单个字符
                k = j + 1
                while k < n and text[k].isalpha():
                    k += 1
                name = text[j + 1:k]
                out.append((_SYMBOLS.get(name, name), mode))
                i = k
                continue
            if text[j] in "{(":
                # 花括号/圆括号都当"一组"：模型常把指数写成 e^(-x^2)，
                # 只取一个 "(" 当上标会很怪。按配对括号取整段，允许嵌套。
                opener = text[j]
                closer = "}" if opener == "{" else ")"
                depth, k = 0, j
                while k < n:
                    if text[k] == opener:
                        depth += 1
                    elif text[k] == closer:
                        depth -= 1
                        if depth == 0:
                            break
                    k += 1
                body = text[j + 1:k]
                i = k + 1
            else:
                body = text[j]
                i = j + 1
            out.append((body, mode))
            continue
        buf += ch
        i += 1
    flush()
    return out


def _plain_fallback(s: str) -> str:
    """把 $...$ 里的 LaTeX 退化成能看的纯文本：JS 没跑起来时至少不显示反斜杠。"""
    text = re.sub(r"\\(frac|dfrac|tfrac|sqrt|text|mathrm|mathbf|mathit|left|right|cdot)\b", "", str(s))
    text = text.replace("$", "")
    # 保留 \alpha 之类的符号，但去掉 LaTeX 的分组花括号
    return text.replace("{", "").replace("}", "")


def _has_math(s: str) -> bool:
    text = str(s)
    return text.count("$") >= 2 and "$" in text


def _rich_text(x, y, s, size, color, anchor="middle", opacity="", weight="", rotate=0.0) -> str:
    """渲染标注文字。

    带 $...$ 的走 foreignObject：前端用 KaTeX 排成真 LaTeX，
    这里先给一个降级用的 <text>（JS 不可用时可见）。
    不带的走轻量标记（x^2 / \\theta / F_1），纯 SVG，导出无损。
    """
    text = str(s)
    if not _has_math(text):
        return _rich_text_plain(x, y, text, size, color, anchor, opacity, weight, rotate)

    fb = _rich_text_plain(x, y, _plain_fallback(text), size, color, anchor, opacity, weight, rotate)
    fb = fb.replace("<text ", '<text class="kxfig-fb" ', 1)
    tr = f' transform="rotate({_num(rotate)} {_num(x)} {_num(y)})"' if rotate else ""
    return (
        f'<g class="kxfig" data-tex="{_esc(text)}" data-x="{_num(x)}" data-y="{_num(y)}" '
        f'data-size="{_num(size)}" data-anchor="{anchor}" data-color="{_esc(color)}" '
        f'data-op="{opacity or 1}"{tr}>' + fb + "</g>"
    )


def _rich_text_plain(x, y, s, size, color, anchor="middle", opacity="", weight="", rotate=0.0) -> str:
    """纯 SVG 文本：上下标用 tspan，符号用 _SYMBOLS 映射。"""
    runs = _parse_rich(str(s))
    op = f' fill-opacity="{opacity}"' if opacity else ""
    extra = ""
    if weight:
        extra += ' font-weight="600"'
    if rotate:
        extra += f' transform="rotate({_num(rotate)} {_num(x)} {_num(y)})"'
    head = (
        f'<text x="{_num(x)}" y="{_num(y)}" fill="{color}"{op} '
        f'font-size="{_num(size)}" text-anchor="{anchor}"{extra}>'
    )
    if all(mode == 0 for _, mode in runs):
        return head + _esc("".join(t for t, _ in runs)) + "</text>"
    body = []
    sub = _num(size * 0.72)
    for text, mode in runs:
        if mode == 0:
            body.append(_esc(text))
        elif mode == 1:
            body.append(f'<tspan baseline-shift="super" font-size="{sub}">{_esc(text)}</tspan>')
        else:
            body.append(f'<tspan baseline-shift="sub" font-size="{sub}">{_esc(text)}</tspan>')
    return head + "".join(body) + "</text>"


def _finite(v) -> bool:
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _nice_ticks(lo: float, hi: float, target: int = 6) -> list[float]:
    """把区间切成"好看"的刻度（1/2/2.5/5 × 10^n）。"""
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo:
        return []
    span = hi - lo
    raw = span / max(2, target)
    mag = 10 ** math.floor(math.log10(raw)) if raw > 0 else 1
    step = mag
    for m in (1, 2, 2.5, 5, 10):
        step = m * mag
        if span / step <= target:
            break
    start = math.ceil(lo / step - 1e-9) * step
    out: list[float] = []
    v = start
    guard = 0
    while v <= hi + step * 1e-9 and guard < 200:
        out.append(round(v, 10))
        v += step
        guard += 1
    return out


def _log_ticks(lo: float, hi: float) -> list[float]:
    """对数轴刻度：整十进位打标，跨度小时补 2、5 的次刻度。"""
    if not (math.isfinite(lo) and math.isfinite(hi)) or hi <= lo or lo <= 0:
        return []
    k0 = int(math.floor(math.log10(lo)))
    k1 = int(math.ceil(math.log10(hi)))
    if k1 - k0 > 8:                       # 跨度太大只看数量级，避免糊成一片
        k0, k1 = k0, k1
    out: list[float] = []
    for k in range(k0, k1 + 1):
        for m in ((1, 2, 5) if (k1 - k0) <= 3 else (1,)):
            v = m * (10.0 ** k)
            if lo * 0.999 <= v <= hi * 1.001:
                out.append(v)
    return out


def _text_units(text: str) -> list[tuple[str, float]]:
    """把文本切成"不可分割的片段"并估算字宽（1.0 = 一个汉字宽）。

    `$...$` 是原子单位（公式不能被折断，也不能按普通字符宽度估）。
    """
    text = str(text)
    units: list[tuple[str, float]] = []
    i, n = 0, len(text)
    while i < n:
        ch = text[i]
        if ch == "$":
            k = text.find("$", i + 1)
            if k > i:
                body = text[i:k + 1]
                units.append((body, _math_width(body)))
                i = k + 1
                continue
        units.append((ch, 1.0 if ord(ch) > 0x2E80 else 0.55))
        i += 1
    return units


def _math_width(body: str) -> float:
    """估算一段 `$...$` 渲染后的宽度（字宽单位）。

    按"字符 0.55 + 命令 0.45"算太保守：KaTeX 会把 x^2、rac 撑得比源码宽，
    低估就会让图注顶满画布甚至溢出（用户看到的"下方小字不全"）。
    """
    inner = body[1:-1] if body.endswith("$") else body[1:]
    n_cmd = len(re.findall(r"\\[A-Za-z]+", inner))
    plain = re.sub(r"\\[A-Za-z]+", "", inner)
    plain = re.sub(r"[{}]", "", plain)
    return len(plain) * 0.62 + n_cmd * 0.5 + 0.5


def _wrap_units(units: list[tuple[str, float]], limit: float) -> list[str]:
    lines: list[str] = []
    cur, width = "", 0.0
    for piece, w in units:
        if piece == "\n":
            lines.append(cur)
            cur, width = "", 0.0
            continue
        if width + w > limit and cur:
            lines.append(cur)
            cur, width = "", 0.0
        cur += piece
        width += w
    if cur:
        lines.append(cur)
    return lines


class Figure:
    """一张图：数据 + 装饰，渲染时统一算坐标。"""

    def __init__(
        self,
        *,
        width: int = W_DEFAULT,
        height: int = H_DEFAULT,
        title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float] | None = None,
        ylim: Sequence[float] | None = None,
        grid: bool = True,
        equal: bool = False,
        bg: str = "",
        padding: float = 0.06,
        axes: bool = True,
        caption: str = "",
        xscale: str = "linear",
        yscale: str = "linear",
        figsize: Sequence[float] | None = None,   # 兼容 matplotlib 写法（英寸，1 英寸≈100px）
        dpi: int | None = None,                   # 兼容用，忽略
    ) -> None:
        if figsize:
            try:
                width = int(float(figsize[0]) * 100)
                height = int(float(figsize[1]) * 100)
            except (TypeError, ValueError, IndexError):
                pass
        self.width = max(240, min(2000, int(width or W_DEFAULT)))
        self.height = max(180, min(2000, int(height or H_DEFAULT)))
        self.title = str(title or "")
        self.xlabel = str(xlabel or "")
        self.ylabel = str(ylabel or "")
        self.xlim = tuple(xlim) if xlim and len(xlim) == 2 else None
        self.ylim = tuple(ylim) if ylim and len(ylim) == 2 else None
        self.grid = bool(grid)
        self.equal = bool(equal)
        self.xscale = str(xscale or "linear")
        self.yscale = str(yscale or "linear")
        self.bg = str(bg or "")
        self.padding = max(0.0, min(0.4, float(padding)))
        # axes=False 时不画坐标轴/刻度/网格/轴名，只留图形本身：
        # 课本插图、几何图、图论图都长这样，带 0 刻度反而像"技术图表"。
        self.axes = bool(axes)
        self.caption = str(caption or "")
        self.caption_color = ""
        self.series: list[dict] = []
        self._color_i = 0
        self._legend = False
        self._cats: dict[int, str] = {}   # 类目轴：索引 -> 原始标签（如"一月"）

    # ---------------- 数据 ----------------
    def _coerce_x(self, xs) -> list[float]:
        """x 允许是类目（字符串）：按顺序落到 0,1,2…，原始标签留着当刻度。"""
        out: list[float] = []
        for i, x in enumerate(xs):
            if _finite(x):
                out.append(float(x))
            else:
                out.append(float(i))
                self._cats[i] = str(x)
        return out
    def _next_color(self, color: str | None) -> str:
        if color:
            self._color_i += 1
            return _color(color, ACCENT)
        c = _SERIES_COLORS[self._color_i % len(_SERIES_COLORS)]
        self._color_i += 1
        return c

    def add_polyline(self, xs, ys, color=None, width=2.0, dash=None, label="", marker="",
                     opacity: float = 1.0) -> None:
        # 保留 NaN 作为"断点"标记：fplot 在定义域外/极点处插入 NaN，
        # 渲染时按断点拆成多条折线，tan(x)、1/x 不会连出竖直的假线。
        pts: list[tuple[float, float]] = []
        xv = self._coerce_x(list(xs))
        for x, y in zip(xv, ys):
            pts.append((float(x), float(y) if _finite(y) else float("nan")))
        if not pts:
            return
        self.series.append({
            "kind": "poly", "pts": pts, "color": self._next_color(color),
            "width": max(0.5, min(12.0, float(width or 2))), "dash": dash,
            "label": str(label or ""), "marker": str(marker or ""),
            "op": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
        })

    def add_scatter(self, xs, ys, color=None, size=4.0, label="") -> None:
        xv = self._coerce_x(list(xs))
        pts = [(float(x), float(y)) for x, y in zip(xv, ys) if _finite(y)]
        if not pts:
            return
        self.series.append({
            "kind": "points", "pts": pts, "color": self._next_color(color),
            "size": max(1.0, min(30.0, float(size or 4))), "label": str(label or ""),
        })

    def add_bar(self, xs, ys, color=None, width=0.6, label="") -> None:
        bars = []
        xv = self._coerce_x(list(xs))
        for x, y in zip(xv, ys):
            if _finite(y):
                bars.append((float(x), float(y)))
        if not bars:
            return
        self.series.append({
            "kind": "bars", "pts": bars, "color": self._next_color(color),
            "bw": max(0.05, min(0.95, float(width or 0.6))), "label": str(label or ""),
        })

    def add_hline(self, y, color=None, dash="6 4", width=1.4, label="") -> None:
        if not _finite(y):
            return
        self.series.append({"kind": "hline", "y": float(y), "color": self._next_color(color),
                            "dash": dash, "width": width, "label": str(label or "")})

    def add_vline(self, x, color=None, dash="6 4", width=1.4, label="") -> None:
        if not _finite(x):
            return
        self.series.append({"kind": "vline", "x": float(x), "color": self._next_color(color),
                            "dash": dash, "width": width, "label": str(label or "")})

    def add_polygon(self, pts, color=None, fill=None, width=2.0, label="", closed=True,
                    fill_opacity: float = 0.0, edge: bool = True) -> None:
        p = []
        for item in pts or []:
            xy = _pair(item)
            if xy is not None:
                p.append(xy)
        if not p and pts:
            _warn("polygon 的点不是 (x, y) 形式，已全部跳过：曲面要写成 [(x, y), ...]，额外的深度值请自己排序用")
            return
        if len(p) < 2:
            return
        self.series.append({
            "kind": "polygon", "pts": p, "color": self._next_color(color),
            "fill": _color(fill, "") if fill else "", "width": max(0.5, min(12.0, float(width or 2))),
            "label": str(label or ""), "closed": bool(closed),
            "fop": max(0.0, min(1.0, float(fill_opacity or 0.0))),
            "edge": bool(edge),
        })

    def add_group(self, items, opacity=1.0, label="") -> None:
        """把一批多边形合成一个图层，整体只做一次透明度合成。

        为什么需要它：半透明曲面如果逐面片设 fill-opacity，几十层面片叠下来
        会把明暗差平均掉——看上去就是"纯色"。改成整组 opacity，组内面片照常
        按光照上色（明暗完整保留），再整层按 opacity 与背景混合。
        """
        clean = []
        for it in items or []:
            try:
                pts = []
                for item in it.get("pts") or []:
                    xy = _pair(item)
                    if xy is not None:
                        pts.append(xy)
                if len(pts) < 3:
                    continue
                clean.append({
                    "pts": pts,
                    "fill": _color(it.get("fill"), "") if it.get("fill") else "",
                    "stroke": _color(it.get("stroke"), "") if it.get("stroke") else "",
                    "width": max(0.0, min(6.0, float(it.get("width", 0.6) or 0.0))),
                })
            except (AttributeError, TypeError, ValueError):
                continue
        if not clean:
            return
        self.series.append({
            "kind": "group", "items": clean,
            "opacity": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
            "label": str(label or ""),
        })

    def add_rect(self, x0, x1, y0, y1, color=None, fill="", opacity=1.0, width=0.0) -> None:
        """任意矩形：直方图柱、热力图格、图例色块都用它。"""
        if not all(_finite(v) for v in (x0, x1, y0, y1)):
            return
        self.series.append({
            "kind": "rect", "x0": float(min(x0, x1)), "x1": float(max(x0, x1)),
            "y0": float(min(y0, y1)), "y1": float(max(y0, y1)),
            "color": self._next_color(color), "fill": _color(fill, "") if fill else "",
            "op": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
            "width": max(0.0, min(12.0, float(width or 0))),
        })

    def add_circle(self, cx, cy, r, color=None, fill="", width=2.0, label="",
                   dash=None, opacity: float = 1.0) -> None:
        if not (_finite(cx) and _finite(cy) and _finite(r)):
            return
        self.series.append({
            "kind": "circle", "cx": float(cx), "cy": float(cy), "r": abs(float(r)),
            "color": self._next_color(color), "fill": _color(fill, "") if fill else "",
            "width": max(0.5, min(12.0, float(width or 2))), "label": str(label or ""),
            "dash": dash, "op": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
        })

    def add_arc(self, cx, cy, r, a1, a2, color=None, width=2.0, dash=None, label="") -> None:
        if not (_finite(cx) and _finite(cy) and _finite(r)):
            return
        self.series.append({
            "kind": "arc", "cx": float(cx), "cy": float(cy), "r": abs(float(r)),
            "a1": float(a1), "a2": float(a2), "color": self._next_color(color),
            "width": max(0.5, min(12.0, float(width or 2))), "dash": dash,
            "label": str(label or ""),
        })

    def add_text(self, x, y, s, color=None, size=13.0, anchor="middle", label="",
                 rotate: float = 0.0, weight: str = "", opacity: float = 1.0) -> None:
        if not (_finite(x) and _finite(y)):
            return
        self.series.append({
            "kind": "text", "x": float(x), "y": float(y), "text": str(s),
            "color": _color(color, "currentColor"), "size": max(7.0, min(48.0, float(size or 13))),
            "anchor": anchor if anchor in ("start", "middle", "end") else "middle",
            "label": str(label or ""), "rot": float(rotate or 0.0),
            "weight": "600" if str(weight) in ("bold", "600", "700", "1", "True") else "",
            "op": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
        })

    def add_path(self, cmds, color=None, fill="", width=2.0, dash=None,
                 fill_opacity: float = 0.0, closed: bool = False) -> None:
        """任意路径：cmds = [("M",x,y), ("L",x,y), ("Q",cx,cy,x,y), ("C",...,x,y), ("Z",)]。

        坐标全部是数据坐标，渲染时才换算；曲线用贝塞尔，够画圆弧、透镜、波形、
        箭头帽、分子键这些"非直线"的东西，比一堆专用图元更省事。
        """
        parsed: list[tuple[str, tuple[float, ...]]] = []
        pts: list[tuple[float, float]] = []
        for item in cmds or []:
            try:
                op = str(item[0]).upper()
                nums = tuple(float(v) for v in item[1:])
            except (TypeError, ValueError, IndexError):
                continue
            if op == "Z":
                parsed.append(("Z", ()))
                continue
            need = {"M": 2, "L": 2, "T": 2, "Q": 4, "S": 4, "C": 6}.get(op)
            if need is None or len(nums) < need:
                continue
            nums = nums[:need]
            parsed.append((op, nums))
            if op in ("M", "L", "T"):
                pts.append((nums[0], nums[1]))
            elif op in ("Q", "S"):
                pts.append((nums[2], nums[3]))
            else:
                pts.append((nums[4], nums[5]))
        if not parsed:
            return
        self.series.append({
            "kind": "path", "cmds": parsed, "pts": pts,
            "color": self._next_color(color), "fill": _color(fill, "") if fill else "",
            "width": max(0.5, min(12.0, float(width or 2))), "dash": dash,
            "fop": max(0.0, min(1.0, float(fill_opacity or 0.0))),
            "closed": bool(closed) or any(op == "Z" for op, _ in parsed),
        })

    def add_ellipse(self, cx, cy, rx, ry, color=None, fill="", width=2.0,
                    dash=None, opacity: float = 1.0) -> None:
        if not all(_finite(v) for v in (cx, cy, rx, ry)):
            return
        self.series.append({
            "kind": "ellipse", "cx": float(cx), "cy": float(cy),
            "rx": abs(float(rx)), "ry": abs(float(ry)),
            "color": self._next_color(color), "fill": _color(fill, "") if fill else "",
            "width": max(0.5, min(12.0, float(width or 2))), "dash": dash,
            "op": max(0.0, min(1.0, float(opacity if opacity is not None else 1.0))),
        })

    def add_arrow(self, x1, y1, x2, y2, color=None, width=1.8, dash=None, label="") -> None:
        if not all(_finite(v) for v in (x1, y1, x2, y2)):
            return
        self.series.append({
            "kind": "arrow", "p1": (float(x1), float(y1)), "p2": (float(x2), float(y2)),
            "color": self._next_color(color), "width": max(0.5, min(12.0, float(width or 1.8))),
            "dash": dash, "label": str(label or ""),
        })

    # ---------------- 范围 ----------------
    def _bounds(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for s in self.series:
            k = s["kind"]
            if k in ("poly", "points", "polygon", "bars"):
                for x, y in s["pts"]:
                    xs.append(x)
                    if _finite(y):
                        ys.append(y)
                    if k == "bars":
                        xs.append(x + s["bw"] / 2)
                        ys.append(0.0)
            elif k == "circle":
                xs += [s["cx"] - s["r"], s["cx"] + s["r"]]
                ys += [s["cy"] - s["r"], s["cy"] + s["r"]]
            elif k == "arc":
                xs += [s["cx"] - s["r"], s["cx"] + s["r"]]
                ys += [s["cy"] - s["r"], s["cy"] + s["r"]]
            elif k == "text":
                xs.append(s["x"])
                ys.append(s["y"])
            elif k == "hline":
                ys.append(s["y"])
            elif k == "vline":
                xs.append(s["x"])
            elif k == "arrow":
                xs += [s["p1"][0], s["p2"][0]]
                ys += [s["p1"][1], s["p2"][1]]
            elif k == "rect":
                xs += [s["x0"], s["x1"]]
                ys += [s["y0"], s["y1"]]
            elif k == "path":
                for px, py in s["pts"]:
                    xs.append(px)
                    ys.append(py)
            elif k == "ellipse":
                xs += [s["cx"] - s["rx"], s["cx"] + s["rx"]]
                ys += [s["cy"] - s["ry"], s["cy"] + s["ry"]]
            elif k == "group":
                for it in s["items"]:
                    for x, y in it["pts"]:
                        xs.append(x)
                        if _finite(y):
                            ys.append(y)
        if not xs or not ys:
            xs, ys = [0.0, 1.0], [0.0, 1.0]
        if self.xlim:
            x0, x1 = float(self.xlim[0]), float(self.xlim[1])
        else:
            x0, x1 = min(xs), max(xs)
        if self.ylim:
            y0, y1 = float(self.ylim[0]), float(self.ylim[1])
        else:
            y0, y1 = min(ys), max(ys)
        # 数据退化成一个点/一条线时给个最小跨度，避免除零
        if abs(x1 - x0) < 1e-9:
            x0, x1 = x0 - 0.5, x1 + 0.5
        if abs(y1 - y0) < 1e-9:
            y0, y1 = y0 - 0.5, y1 + 0.5
        if self.padding and not (self.xlim and self.ylim):
            px = (x1 - x0) * self.padding
            py = (y1 - y0) * self.padding
            if not self.xlim:
                x0 -= px
                x1 += px
            if not self.ylim:
                y0 -= py
                y1 += py
        return x0, x1, y0, y1

    # ---------------- 渲染 ----------------
    def _wrap_caption(self, text: str, size: float, limit_lines: int) -> list[str]:
        """按画布宽度折行；`$...$` 是原子单位，绝不从中间切断。"""
        # 左右各留 26px：估宽总有偏差，贴边就是"最后一行被裁掉"
        limit = max(16.0, (self.width - 52) / (size * 0.98))
        return _wrap_units(_text_units(text), limit)

    def _caption_fits(self, lines: list[str], size: float) -> bool:
        limit = max(16.0, (self.width - 52) / (size * 0.98))
        return all(sum(w for _u, w in _text_units(ln)) <= limit + 0.01 for ln in lines)

    def caption_layout(self) -> tuple[list[str], float]:
        """图注排版：行数超 5 或单行仍超宽就缩字号，宁可小一点也不截断。"""
        text = self.caption.strip()
        if not text:
            return [], 12.5
        for size in (12.5, 12.0, 11.5, 11.0, 10.5, 10.0, 9.5, 9.0):
            lines = self._wrap_caption(text, size, 5)
            if len(lines) <= 5 and self._caption_fits(lines, size):
                return lines, size
        return self._wrap_caption(text, 9.0, 5)[:5], 9.0

    def _caption_lines(self) -> list[str]:
        return self.caption_layout()[0]

    def _margins(self) -> tuple[float, float, float, float]:
        """画布四周留白。无坐标轴时要贴合内容：留白只够放文字，不摆空框。"""
        caps, cap_size = self.caption_layout()
        row = cap_size * 1.42
        if self.axes:
            return 58.0, 22.0, 40.0 if self.title else 22.0, 48.0 + len(caps) * row
        top = 38.0 if self.title else 12.0
        # 图注整体占 len(caps)*row，再留 20px 余量，免得最后一行贴着图形
        bottom = (20.0 + len(caps) * row) if caps else 12.0
        return 12.0, 12.0, top, bottom

    def _fit(self, box: tuple[float, float, float, float]) -> tuple[float, float, float, float]:
        """把数据范围适配到画布：等比例模式下按较小缩放比扩另一轴，圆才不瘪。"""
        x0, x1, y0, y1 = box
        left, right, top, bottom = self._margins()
        pw = max(20.0, self.width - left - right)
        ph = max(20.0, self.height - top - bottom)
        if not self.equal:
            return x0, x1, y0, y1
        # 用绝对跨度算缩放比：y 向下（ylim=(高,0)）时跨度为负，
        # 直接除会把缩放比算成负数、再把 x 轴镜像反掉。
        sx = pw / abs(x1 - x0)
        sy = ph / abs(y1 - y0)
        s = min(sx, sy)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if sx > sy:
            half = pw / s / 2
            x0, x1 = cx - half, cx + half
        elif sy > sx:
            half = ph / s / 2
            if y0 <= y1:          # 常规 y 向上
                y0, y1 = cy - half, cy + half
            else:                 # y 向下：扩范围但保持 y0 > y1 的方向
                y0, y1 = cy + half, cy - half
        return x0, x1, y0, y1

    def data_scale(self) -> float:
        """当前设置下 1 个数据单位等于多少像素（等比例取较小边）。"""
        left, right, top, bottom = self._margins()
        pw = max(20.0, self.width - left - right)
        ph = max(20.0, self.height - top - bottom)
        x0, x1, y0, y1 = self._fit(self._bounds())
        return min(pw / abs(x1 - x0), ph / abs(y1 - y0))

    def svg(self) -> str:
        W, H = self.width, self.height
        left, right, top, bottom = self._margins()
        pw = max(20.0, W - left - right)
        ph = max(20.0, H - top - bottom)
        x0, x1, y0, y1 = self._fit(self._bounds())

        logx = str(self.xscale or "").lower().startswith("log")
        logy = str(self.yscale or "").lower().startswith("log")
        if logx:
            x0 = max(x0, 1e-12)
            x1 = max(x1, x0 * 10)
        if logy:
            y0 = max(y0, 1e-12)
            y1 = max(y1, y0 * 10)

        def X(v: float) -> float:
            if logx:
                v = max(float(v), 1e-12)
                return left + (math.log10(v) - math.log10(x0)) / (math.log10(x1) - math.log10(x0)) * pw
            return left + (v - x0) / (x1 - x0) * pw

        def Y(v: float) -> float:
            if logy:
                v = max(float(v), 1e-12)
                return top + (math.log10(y1) - math.log10(v)) / (math.log10(y1) - math.log10(y0)) * ph
            return top + (y1 - v) / (y1 - y0) * ph


        parts: list[str] = []
        parts.append(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
            f'viewBox="0 0 {W} {H}" role="img" '
            f'font-family="\'Microsoft YaHei UI\',\'Segoe UI\',\'PingFang SC\',sans-serif">'
        )
        if self.bg:
            parts.append(f'<rect x="0" y="0" width="{W}" height="{H}" fill="{_color(self.bg, "#ffffff")}"/>')

        if logx:
            xt = _log_ticks(x0, x1)
        elif self._cats:
            xt = sorted(self._cats.keys())
        else:
            xt = _nice_ticks(x0, x1, 7)
        yt = _log_ticks(y0, y1) if logy else _nice_ticks(y0, y1, 6)

        if self.axes:
            # 网格
            if self.grid:
                g = ['<g stroke="currentColor" stroke-opacity="0.13" stroke-width="1">']
                for t in xt:
                    g.append(f'<line x1="{_num(X(t))}" y1="{_num(top)}" x2="{_num(X(t))}" y2="{_num(top + ph)}"/>')
                for t in yt:
                    g.append(f'<line x1="{_num(left)}" y1="{_num(Y(t))}" x2="{_num(left + pw)}" y2="{_num(Y(t))}"/>')
                g.append("</g>")
                parts.append("".join(g))

            # 坐标轴：0 在范围内就画在 0 上，否则贴边；
            # 类目轴（柱状图）例外——0 往往落在第一根柱子中间，轴要贴左边缘
            ax_y = Y(0) if y0 <= 0 <= y1 else top + ph
            ax_x = X(0) if (x0 <= 0 <= x1 and not self._cats) else left
            axis = ['<g stroke="currentColor" stroke-opacity="0.55" stroke-width="1.3">']
            axis.append(f'<line x1="{_num(left)}" y1="{_num(ax_y)}" x2="{_num(left + pw)}" y2="{_num(ax_y)}"/>')
            axis.append(f'<line x1="{_num(ax_x)}" y1="{_num(top)}" x2="{_num(ax_x)}" y2="{_num(top + ph)}"/>')
            axis.append("</g>")
            parts.append("".join(axis))

            # 箭头（只在轴确实贴边时给方向感，避免和数据打架）
            arrow = ['<g fill="currentColor" fill-opacity="0.55">']
            arrow.append(
                f'<path d="M {_num(left + pw)} {_num(ax_y)} l -7 -3.6 l 0 7.2 z"/>'
            )
            arrow.append(
                f'<path d="M {_num(ax_x)} {_num(top)} l -3.6 7 l 7.2 0 z"/>'
            )
            arrow.append("</g>")
            parts.append("".join(arrow))

            # 刻度
            ticks = ['<g fill="currentColor" fill-opacity="0.62" font-size="11">']
            for t in xt:
                tx = X(t)
                ticks.append(f'<line x1="{_num(tx)}" y1="{_num(ax_y)}" x2="{_num(tx)}" y2="{_num(ax_y + 4)}" stroke="currentColor" stroke-opacity="0.55"/>')
                label = self._cats.get(int(t)) if self._cats else None
                text = label if label is not None else _fmt_tick(t)
                ticks.append(
                    f'<text x="{_num(tx)}" y="{_num(ax_y + 16)}" text-anchor="middle">{_esc(text)}</text>'
                )
            for t in yt:
                if abs(t) < 1e-9 and y0 <= 0 <= y1:
                    continue
                ty = Y(t)
                ticks.append(f'<line x1="{_num(ax_x - 4)}" y1="{_num(ty)}" x2="{_num(ax_x)}" y2="{_num(ty)}" stroke="currentColor" stroke-opacity="0.55"/>')
                ticks.append(
                    f'<text x="{_num(ax_x - 7)}" y="{_num(ty + 3.6)}" text-anchor="end">{_esc(_fmt_tick(t))}</text>'
                )
            ticks.append("</g>")
            parts.append("".join(ticks))

            # 轴名（无坐标轴时一并省掉：没有轴就没有轴名）
            if self.xlabel:
                parts.append(_rich_text(left + pw / 2, top + ph + 30, self.xlabel, 12.5,
                                        "currentColor", "middle", opacity="0.75"))
            if self.ylabel:
                ymid = top + ph / 2
                parts.append(_rich_text(14, ymid, self.ylabel, 12.5, "currentColor", "middle",
                                        opacity="0.75", rotate=-90))

        if self.title:
            parts.append(_rich_text(W / 2, 22 if self.axes else 24, self.title, 15,
                                    "currentColor", "middle", weight="bold"))

        # 数据系列
        parts.append(self._render_series(X, Y))

        # 图例
        if self._legend and self.axes:
            parts.append(self._render_legend(W, top, xt, x0, x1, y0, y1))

        # 图注：贴在画布底部居中，跟随正文色但压低对比，像课本插图下方的说明
        caps, cap_size = self.caption_layout()
        if caps:
            row = cap_size * 1.42
            y = H - 12 - (len(caps) - 1) * row
            for i, line in enumerate(caps):
                parts.append(_rich_text(W / 2, y + i * row, line, cap_size,
                                        _color(self.caption_color, "currentColor"), "middle",
                                        opacity="" if self.caption_color else "0.72"))

        parts.append("</svg>")
        return "".join(parts)

    def _render_series(self, X, Y) -> str:
        out: list[str] = []
        for s in self.series:
            k = s["kind"]
            if k == "group":                      # 组图层自带颜色，没有统一 color 字段
                out.append(f'<g opacity="{_num(s["opacity"])}">')
                for it in s["items"]:
                    gp = " ".join(
                        f"{_num(X(x))},{_num(Y(y))}" for x, y in it["pts"]
                    )
                    out.append(
                        f'<polygon points="{gp}" fill="{it["fill"] or "none"}" '
                        f'stroke="{it["stroke"] or "none"}" '
                        f'stroke-width="{_num(it["width"])}" stroke-linejoin="round"/>'
                    )
                out.append("</g>")
                continue
            col = s["color"]
            w = s.get("width", 2)
            dash = _dash(s.get("dash"))
            if k == "poly":
                # 遇到 NaN 断点就切段；另外对"跨极点"的跳变（tan/1x）也断开：
                # 相邻两点跨越了大半张图且正负号翻转，基本就是渐近线，连起来是假线。
                segs: list[list[tuple[float, float]]] = []
                cur: list[tuple[float, float]] = []
                yspan = abs(self._y1() - self._y0()) or 1.0
                maxjump = yspan * 0.8
                for x, y in s["pts"]:
                    if not _finite(y):
                        if cur:
                            segs.append(cur)
                        cur = []
                        continue
                    if cur:
                        px, py = cur[-1]
                        if abs(y - py) > maxjump and (y > 0) != (py > 0):
                            segs.append(cur)
                            cur = []
                    cur.append((x, y))
                if cur:
                    segs.append(cur)
                for seg in segs:
                    if len(seg) == 1:
                        out.append(f'<circle cx="{_num(X(seg[0][0]))}" cy="{_num(Y(seg[0][1]))}" r="{_num(w)}" fill="{col}"/>')
                        continue
                    pts = " ".join(f"{_num(X(x))},{_num(Y(y))}" for x, y in seg)
                    op = s.get("op", 1.0)
                    op_attr = f' stroke-opacity="{_num(op)}"' if op < 0.999 else ""
                    out.append(
                        f'<polyline points="{pts}" fill="none" stroke="{col}" '
                        f'stroke-width="{_num(w)}" stroke-linejoin="round" stroke-linecap="round"'
                        f'{op_attr}{dash}/>'
                    )
                    if s.get("marker") == "o":
                        for x, y in seg:
                            out.append(f'<circle cx="{_num(X(x))}" cy="{_num(Y(y))}" r="2.6" fill="{col}"/>')
            elif k == "points":
                r = s["size"]
                for x, y in s["pts"]:
                    out.append(
                        f'<circle cx="{_num(X(x))}" cy="{_num(Y(y))}" r="{_num(r)}" fill="{col}" '
                        f'fill-opacity="0.85" stroke="none"/>'
                    )
            elif k == "bars":
                bw = s["bw"]
                for x, y in s["pts"]:
                    x1 = X(x - bw / 2)
                    x2 = X(x + bw / 2)
                    y0 = Y(0)
                    y1 = Y(y)
                    out.append(
                        f'<rect x="{_num(min(x1, x2))}" y="{_num(min(y0, y1))}" '
                        f'width="{_num(abs(x2 - x1))}" height="{_num(abs(y1 - y0))}" '
                        f'fill="{col}" fill-opacity="0.78" stroke="{col}" stroke-width="1"/>'
                    )
            elif k == "rect":
                rx1, rx2 = X(s["x0"]), X(s["x1"])
                ry1, ry2 = Y(s["y0"]), Y(s["y1"])
                rfill = s.get("fill") or "none"
                stroke = f' stroke="{col}" stroke-width="{_num(w)}"' if s.get("width") else ""
                out.append(
                    f'<rect x="{_num(min(rx1, rx2))}" y="{_num(min(ry1, ry2))}" '
                    f'width="{_num(abs(rx2 - rx1))}" height="{_num(abs(ry2 - ry1))}" '
                    f'fill="{rfill}" fill-opacity="{_num(s.get("op", 1.0))}"{stroke}/>'
                )
            elif k == "hline":
                out.append(
                    f'<line x1="{_num(X(self._x0()))}" y1="{_num(Y(s["y"]))}" '
                    f'x2="{_num(X(self._x1()))}" y2="{_num(Y(s["y"]))}" '
                    f'stroke="{col}" stroke-width="{_num(w)}"{dash}/>'
                )
            elif k == "vline":
                out.append(
                    f'<line x1="{_num(X(s["x"]))}" y1="{_num(Y(self._y0()))}" '
                    f'x2="{_num(X(s["x"]))}" y2="{_num(Y(self._y1()))}" '
                    f'stroke="{col}" stroke-width="{_num(w)}"{dash}/>'
                )
            elif k == "polygon":
                pts = [(X(x), Y(y)) for x, y in s["pts"]]
                p = " ".join(f"{_num(x)},{_num(y)}" for x, y in pts)
                fill = s.get("fill") or "none"
                fop = s.get("fop") or 0.0
                fop_attr = f' fill-opacity="{_num(fop)}"' if (fill != "none" and fop) else ""
                if s.get("closed"):
                    # edge=False：曲面拼面时不要描边，否则每块之间都是缝
                    stroke_attr = (
                        f'stroke="{col}" stroke-width="{_num(w)}" stroke-linejoin="round"'
                        if s.get("edge", True) else 'stroke="none"'
                    )
                    out.append(
                        f'<polygon points="{p}" fill="{fill}"{fop_attr} {stroke_attr}{dash}/>'
                    )
                else:
                    # 不闭合（例如直角的方角标记）必须用 polyline，polygon 会自动封口
                    out.append(
                        f'<polyline points="{p}" fill="none" stroke="{col}" '
                        f'stroke-width="{_num(w)}" stroke-linejoin="round" stroke-linecap="round"{dash}/>'
                    )
            elif k == "path":
                d = []
                for op, nums in s["cmds"]:
                    if op == "Z":
                        d.append("Z")
                        continue
                    seq = [_num(X(nums[i]) if i % 2 == 0 else Y(nums[i])) for i in range(len(nums))]
                    d.append(op + " " + " ".join(seq))
                pfill = s.get("fill") or "none"
                fop = s.get("fop") or 0.0
                fop_attr = f' fill-opacity="{_num(fop)}"' if (pfill != "none" and fop) else ""
                out.append(
                    f'<path d="{" ".join(d)}" fill="{pfill}"{fop_attr} stroke="{col}" '
                    f'stroke-width="{_num(w)}" stroke-linejoin="round" stroke-linecap="round"{dash}/>'
                )
            elif k == "ellipse":
                out.append(
                    f'<ellipse cx="{_num(X(s["cx"]))}" cy="{_num(Y(s["cy"]))}" '
                    f'rx="{_num(abs(X(s["cx"] + s["rx"]) - X(s["cx"])))}" '
                    f'ry="{_num(abs(Y(s["cy"] + s["ry"]) - Y(s["cy"])))}" '
                    f'fill="{s.get("fill") or "none"}" stroke="{col}" '
                    f'stroke-width="{_num(w)}" stroke-opacity="{_num(s.get("op", 1.0))}"{dash}/>'
                )
            elif k == "circle":
                # 用椭圆写：非等比例坐标下，数据里的"圆"在屏幕上本来就该是椭圆。
                # 以前两个方向都用 x 轴半径，纵向会超出画布（等于把圆画大了）。
                rx = abs(X(s["cx"] + s["r"]) - X(s["cx"]))
                ry = abs(Y(s["cy"] + s["r"]) - Y(s["cy"]))
                out.append(
                    f'<ellipse cx="{_num(X(s["cx"]))}" cy="{_num(Y(s["cy"]))}" '
                    f'rx="{_num(rx)}" ry="{_num(ry)}" '
                    f'fill="{s.get("fill") or "none"}" stroke="{col}" '
                    f'stroke-width="{_num(w)}" stroke-opacity="{_num(s.get("op", 1.0))}"{dash}/>'
                )
            elif k == "arc":
                # 用折线逼近圆弧：避免 SVG 弧线在 y 轴翻转时的 sweep 方向坑
                a1, a2 = s["a1"], s["a2"]
                while a2 < a1:
                    a2 += 360
                n = max(8, int(abs(a2 - a1) / 4))
                pts = []
                for i in range(n + 1):
                    a = math.radians(a1 + (a2 - a1) * i / n)
                    pts.append((s["cx"] + s["r"] * math.cos(a), s["cy"] + s["r"] * math.sin(a)))
                p = " ".join(f"{_num(X(x))},{_num(Y(y))}" for x, y in pts)
                out.append(
                    f'<polyline points="{p}" fill="none" stroke="{col}" '
                    f'stroke-width="{_num(w)}" stroke-linecap="round"{dash}/>'
                )
            elif k == "text":
                tx, ty = X(s["x"]), Y(s["y"])
                op = s.get("op", 1.0)
                out.append(_rich_text(tx, ty, s["text"], s["size"], s["color"], s["anchor"],
                                      opacity=_num(op) if op < 1 else "",
                                      weight=s.get("weight") or "",
                                      rotate=float(s.get("rot") or 0.0)))
            elif k == "arrow":
                x1, y1 = X(s["p1"][0]), Y(s["p1"][1])
                x2, y2 = X(s["p2"][0]), Y(s["p2"][1])
                out.append(
                    f'<line x1="{_num(x1)}" y1="{_num(y1)}" x2="{_num(x2)}" y2="{_num(y2)}" '
                    f'stroke="{col}" stroke-width="{_num(w)}" stroke-linecap="round"{dash}/>'
                )
                ang = math.atan2(y2 - y1, x2 - x1)
                L, Wd = 10.0, 5.0
                p1 = (x2 - L * math.cos(ang) + Wd * math.sin(ang), y2 - L * math.sin(ang) - Wd * math.cos(ang))
                p2 = (x2 - L * math.cos(ang) - Wd * math.sin(ang), y2 - L * math.sin(ang) + Wd * math.cos(ang))
                out.append(
                    f'<polygon points="{_num(x2)},{_num(y2)} {_num(p1[0])},{_num(p1[1])} '
                    f'{_num(p2[0])},{_num(p2[1])}" fill="{col}"/>'
                )
        return "".join(out)

    def _x0(self):
        return self._bounds()[0]

    def _x1(self):
        return self._bounds()[1]

    def _y0(self):
        return self._bounds()[2]

    def _y1(self):
        return self._bounds()[3]

    def _render_legend(self, W: int, top: int, xt, x0, x1, y0, y1) -> str:
        items = [s for s in self.series if s.get("label")]
        if not items:
            return ""
        row = 18
        width = max(len(str(s["label"])) * 12 + 46 for s in items)
        h = row * len(items) + 10
        bx = W - width - 14
        by = top + 6
        out = [
            f'<g><rect x="{_num(bx)}" y="{_num(by)}" width="{_num(width)}" height="{_num(h)}" rx="7" '
            f'fill="currentColor" fill-opacity="0.05" stroke="currentColor" stroke-opacity="0.18"/>'
        ]
        for i, s in enumerate(items):
            y = by + 14 + i * row
            out.append(
                f'<line x1="{_num(bx + 9)}" y1="{_num(y - 4)}" x2="{_num(bx + 30)}" y2="{_num(y - 4)}" '
                f'stroke="{s["color"]}" stroke-width="2.6"/>'
            )
            out.append(
                f'<text x="{_num(bx + 37)}" y="{_num(y)}" fill="currentColor" fill-opacity="0.8" '
                f'font-size="11.5">{_esc(s["label"])}</text>'
            )
        out.append("</g>")
        return "".join(out)


# --------------------------------------------------------------------------- 模块级 API
def figure(**kwargs) -> Figure:
    global _CUR
    # 执行器给的图注先挂上；模型自己写了 caption= 就以它为准
    if _PENDING_CAPTION and not kwargs.get("caption"):
        kwargs["caption"] = _PENDING_CAPTION
    _CUR = Figure(**kwargs)
    return _CUR


def _ensure() -> Figure:
    global _CUR
    if _CUR is None:
        _CUR = Figure(caption=_PENDING_CAPTION)
    return _CUR


def reset() -> None:
    global _CUR, _PENDING_CAPTION
    _CUR = None
    _PENDING_CAPTION = ""
    _OUTPUT.clear()
    _WARN.clear()
    _SCENE.clear()


def take_warnings() -> list[str]:
    """取出本次执行里的"画不出来"告警（执行器用）。"""
    out = list(_WARN)
    _WARN.clear()
    return out


def plot(x, y=None, **kw) -> None:
    """plot(xs, ys) 或 plot([(x1,y1),...])。"""
    f = _ensure()
    if y is None:
        pts = list(x or [])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
    else:
        xs, ys = x, y
    f.add_polyline(xs, ys, **kw)


def scatter(x, y=None, **kw) -> None:
    f = _ensure()
    if y is None:
        pts = list(x or [])
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
    else:
        xs, ys = x, y
    f.add_scatter(xs, ys, **kw)


def bar(x, y=None, **kw) -> None:
    f = _ensure()
    if y is None:
        items = list(x or [])
        xs = [p[0] for p in items]
        ys = [p[1] for p in items]
    else:
        xs, ys = x, y
    f.add_bar(xs, ys, **kw)


def hline(y, x0=None, x1=None, **kw) -> None:
    """水平线；给了 x0/x1 就只画这一段（数据坐标），方便画辅助线/尺寸线。"""
    f = _ensure()
    if x0 is None and x1 is None:
        f.add_hline(y, **kw)
        return
    xs = f._x0() if x0 is None else x0
    xe = f._x1() if x1 is None else x1
    f.add_polyline([xs, xe], [y, y], **kw)


def vline(x, y0=None, y1=None, **kw) -> None:
    """竖直线；给了 y0/y1 就只画这一段（数据坐标）。"""
    f = _ensure()
    if y0 is None and y1 is None:
        f.add_vline(x, **kw)
        return
    ys = f._y0() if y0 is None else y0
    ye = f._y1() if y1 is None else y1
    f.add_polyline([x, x], [ys, ye], **kw)


def line(x1, y1, x2, y2, **kw) -> None:
    _ensure().add_polyline([x1, x2], [y1, y2], **kw)


def polygon(points, **kw) -> None:
    _ensure().add_polygon(points, **kw)


def circle(cx, cy, r, **kw) -> None:
    _ensure().add_circle(cx, cy, r, **kw)


def point(x, y, **kw) -> None:
    kw.setdefault("size", 4)
    _ensure().add_scatter([x], [y], **kw)


def text(x, y, s, **kw) -> None:
    _ensure().add_text(x, y, s, **kw)


def paragraph(x, y, s, *, size: float = 13.0, width: float = 420.0,
              align: str = "left", line_height: float = 1.6,
              color: str = "", bold: bool = False) -> float:
    """把一段话自动折行画出来（课本图旁那种说明栏），返回写完时的 y。

    比连续调用 dp.text 省事：行距、折行、对齐都统一，不会被长短不一撑歪。
    支持 `$...$` 混排；换行用 \n。
    """
    f = _ensure()
    fs = float(size)
    limit = max(8.0, float(width) / (fs * 0.98))
    rows: list[str] = []
    for part in str(s).split("\n"):
        rows.extend(_wrap_units(_text_units(part), limit) or [""])
    anchor_map = {"left": "start", "center": "middle", "right": "end"}
    anc = anchor_map.get(str(align), "start")
    step = fs * float(line_height)
    cy = float(y)
    for row in rows:
        f.add_text(x, cy, row, color=color or None, size=fs, anchor=anc,
                   weight="bold" if bold else "")
        cy += step
    return cy


def annotate(x, y, s, **kw) -> None:
    _ensure().add_text(x, y, s, **kw)


def arc(cx, cy, r, a1, a2, **kw) -> None:
    _ensure().add_arc(cx, cy, r, a1, a2, **kw)


def arrow(x1, y1, x2, y2, **kw) -> None:
    _ensure().add_arrow(x1, y1, x2, y2, **kw)


# ---------------- 通用图元：想画什么由你自己决定 ----------------
def canvas(width: float = 720, height: float = 460, *, ydown: bool = True,
           caption: str = "", bg: str = "") -> None:
    """自由画布：坐标就是你脑子里那张纸的坐标，左上角 (0,0)、y 向下。

    想画电路、光路、受力图、晶体结构、流程图……不用找"图类"，
    用 line / path / circle / rect / text 自己算坐标摆出来就行。
    """
    figure(
        width=int(width), height=int(height), grid=False, axes=False,
        xlim=(0, float(width)),
        ylim=(float(height), 0) if ydown else (0, float(height)),
        equal=True, padding=0.0, caption=caption, bg=bg,
    )


def path(cmds, **kw) -> None:
    """任意曲线/折线：cmds=[("M",x,y),("L",x,y),("Q",cx,cy,x,y),("C",...,x,y),("Z",)]。

    坐标是数据坐标不是像素，缩放后不会糊。画圆弧用三次贝塞尔近似即可：
    ("M",x0,y0) -> ("C",...) -> ("Z",)。
    """
    _ensure().add_path(cmds, **kw)


def polyline(points, **kw) -> None:
    """一串点连成的折线（和 plot 等价，但读起来更直观）。"""
    pts = list(points or [])
    if not pts:
        return
    _ensure().add_polyline([p[0] for p in pts], [p[1] for p in pts], **kw)


def rect(x0, y0, w, h, **kw) -> None:
    """矩形：给左上角与宽高（数据坐标，y 向上时 y0 是底边）。"""
    f = _ensure()
    f.add_rect(x0, x0 + w, y0, y0 + h, **kw)


def ellipse(cx, cy, rx, ry, **kw) -> None:
    _ensure().add_ellipse(cx, cy, rx, ry, **kw)


def dot(x, y, r=3.5, color="", **kw) -> None:
    """小圆点（半径按像素算，不受坐标尺度影响）：标顶点、焊点、质点都用它。"""
    f = _ensure()
    scale = f.data_scale() or 1.0
    col = kw.pop("color", "") or color or "currentColor"
    wd = kw.pop("width", 1.0)
    f.add_circle(x, y, float(r) / scale, color=col, fill=kw.pop("fill", col),
                 width=wd, label=kw.pop("label", ""))


# ---------------- 颜色：曲面着色要用 ----------------
# 模型要画"有光照/按曲率上色"的实体曲面，本质就是：每个小四边形选一个颜色并填充。
# 这里只提供取色和混色，画什么面、怎么排序由模型自己决定。
_CMAPS = {
    "viridis": ["#440154", "#414487", "#2a788e", "#22a884", "#7ad151", "#fde725"],
    "plasma": ["#0d0887", "#7e03a8", "#cc4778", "#f89540", "#f0f921"],
    "coolwarm": ["#3b4cc0", "#7b9ff9", "#dddddd", "#f2a582", "#b40426"],
    "blues": ["#f7fbff", "#c6dbef", "#6baed6", "#2171b5", "#08306b"],
    "gray": ["#1a1a1a", "#f5f5f5"],
    "earth": ["#2b6cb0", "#38a169", "#d69e2e", "#c05621", "#7b341e"],
}


def _hex_rgb(c: str) -> tuple[int, int, int]:
    s = str(c).strip()
    if s.startswith("#") and len(s) == 7:
        try:
            return int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)
        except ValueError:
            pass
    return (128, 128, 128)


def _rgb_hex(r: float, g: float, b: float) -> str:
    f = lambda v: max(0, min(255, int(round(v))))  # noqa: E731
    return f"#{f(r):02x}{f(g):02x}{f(b):02x}"


def mix(c1: str, c2: str, t: float) -> str:
    """两色线性插值：t=0 取 c1，t=1 取 c2。"""
    t = max(0.0, min(1.0, float(t)))
    r1, g1, b1 = _hex_rgb(c1)
    r2, g2, b2 = _hex_rgb(c2)
    return _rgb_hex(r1 + (r2 - r1) * t, g1 + (g2 - g1) * t, b1 + (b2 - b1) * t)


def shade(color: str, k: float) -> str:
    """光照：k>0 提亮（朝白），k<0 压暗（朝黑），范围 -1..1。"""
    k = max(-1.0, min(1.0, float(k)))
    return mix(color, "#ffffff", k) if k >= 0 else mix(color, "#000000", -k)


def cmap(t: float, name: str = "viridis") -> str:
    """标量→颜色：按曲率/高度/温度上色时用它，t 会被裁到 0..1。"""
    stops = _CMAPS.get(str(name or "viridis").lower()) or _CMAPS["viridis"]
    t = max(0.0, min(1.0, float(t)))
    if len(stops) == 1:
        return stops[0]
    pos = t * (len(stops) - 1)
    i = min(len(stops) - 2, int(pos))
    return mix(stops[i], stops[i + 1], pos - i)


def project(x, y, z, azim: float = -60.0, elev: float = 22.0):
    """把三维点投影成平面坐标（正交投影），自己画三维图时用它算坐标。

    axim/elev 单位是度；返回 (u, v)，直接丢给 line/polygon 就能画。
    """
    a = math.radians(float(azim))
    e = math.radians(float(elev))
    xr = float(x) * math.cos(a) - float(y) * math.sin(a)
    yr = float(x) * math.sin(a) + float(y) * math.cos(a)
    return xr, float(z) * math.cos(e) - yr * math.sin(e)


# ---------------- 三维曲面渲染 ----------------
# 没有 GPU，但矢量图不需要 GPU：细分 → 背面剔除 → 按深度排序 → 逐面填充着色，
# 就是一套"画家算法"的软件渲染。模型只描述曲面（f(u,v) 和范围），
# 剩下的法向、光照、遮挡顺序这里统一处理，避免它自己写错导致空图/条纹。
def _proj3(x, y, z, azim: float, elev: float) -> tuple[float, float, float]:
    """正交投影到屏幕坐标，附带深度（越大越远）。"""
    a = math.radians(float(azim))
    e = math.radians(float(elev))
    xr = x * math.cos(a) - y * math.sin(a)
    yr = x * math.sin(a) + y * math.cos(a)
    return xr, z * math.cos(e) - yr * math.sin(e), yr * math.cos(e) + z * math.sin(e)


def _surf_norm_light(nx, ny, nz, lx, ly, lz):
    ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
    return abs((nx * lx + ny * ly + nz * lz) / ln)


def _sample_surface(spec: dict, azim: float, elev: float) -> dict:
    """采样一个参数曲面：三维点、投影点、标量值。"""
    f = spec["f"]
    fu0, fu1 = spec["u"]
    fv0, fv1 = spec["v"]
    NU = max(2, min(200, int(spec.get("nu", 32))))
    NV = max(2, min(400, int(spec.get("nv", 64))))
    scalar = spec.get("scalar")

    grid: list[list[tuple[float, float, float]]] = []
    vals: list[list[float]] = []
    for i in range(NU + 1):
        u = fu0 + (fu1 - fu0) * i / NU
        row, vrow = [], []
        for j in range(NV + 1):
            v = fv0 + (fv1 - fv0) * j / NV
            try:
                x, y, z = f(u, v)
                x, y, z = float(x), float(y), float(z)
            except Exception:
                x = y = z = float("nan")
            row.append((x, y, z))
            if scalar is not None:
                try:
                    vrow.append(float(scalar(u, v)))
                except Exception:
                    vrow.append(float("nan"))
            else:
                vrow.append(z)
        grid.append(row)
        vals.append(vrow)

    proj = [[_proj3(*pt, azim, elev) for pt in row] for row in grid]
    return {"grid": grid, "vals": vals, "proj": proj, "nu": NU, "nv": NV}


def _map_pt(q, mp):
    if not mp:
        return q
    sc, ox, oy, xmin, ymin = mp
    return (sc * (q[0] - xmin) + ox, sc * (q[1] - ymin) + oy, q[2])


def _surface_quads(sample: dict, spec: dict) -> list[tuple]:
    """把采样结果变成面片：[(深度, 屏幕四边形, 颜色, 透明度)]。"""
    grid, vals, proj = sample["grid"], sample["vals"], sample["proj"]
    NU, NV = sample["nu"], sample["nv"]
    mp = spec.get("_map")
    cmap_name = str(spec.get("cmap_name") or "")
    color = spec.get("color") or "#6f93c8"
    ambient = float(spec.get("ambient", 0.25))
    diffuse = float(spec.get("diffuse", 0.75))
    opacity = max(0.0, min(1.0, float(spec.get("opacity", 1.0) or 1.0)))
    light = spec.get("light") or (-0.35, 0.45, 0.82)
    Ln0 = math.sqrt(light[0] ** 2 + light[1] ** 2 + light[2] ** 2) or 1.0
    LX, LY, LZ = light[0] / Ln0, light[1] / Ln0, light[2] / Ln0
    cull = bool(spec.get("cull", opacity >= 0.995))

    flat = [v for row in vals for v in row if _finite(v)]
    lo = min(flat) if flat else 0.0
    hi = max(flat) if flat else 1.0
    if not _finite(lo) or not _finite(hi) or abs(hi - lo) < 1e-12:
        lo, hi = 0.0, 1.0
    vmin = spec.get("vmin")
    vmax = spec.get("vmax")
    vmin = lo if vmin is None else float(vmin)
    vmax = hi if vmax is None else float(vmax)
    span = (vmax - vmin) or 1.0

    out: list[tuple] = []
    for i in range(NU):
        for j in range(NV):
            p00, p10 = grid[i][j], grid[i + 1][j]
            p11, p01 = grid[i + 1][j + 1], grid[i][j + 1]
            if not all(_finite(c) for pt in (p00, p10, p11, p01) for c in pt):
                continue
            q = [_map_pt(proj[i][j], mp), _map_pt(proj[i + 1][j], mp),
                 _map_pt(proj[i + 1][j + 1], mp), _map_pt(proj[i][j + 1], mp)]

            # 屏幕空间有向面积 < 0 是背面。不透明曲面必须剔掉；半透明整层合成时
            # 保留背面更完整（从背面看也不会消失）。
            area = 0.0
            for k in range(4):
                ax, ay = q[k][0], q[k][1]
                bx, by = q[(k + 1) % 4][0], q[(k + 1) % 4][1]
                area += ax * by - bx * ay
            if cull and area <= 0:
                continue

            e1 = (p10[0] - p00[0], p10[1] - p00[1], p10[2] - p00[2])
            e2 = (p01[0] - p00[0], p01[1] - p00[1], p01[2] - p00[2])
            nx = e1[1] * e2[2] - e1[2] * e2[1]
            ny = e1[2] * e2[0] - e1[0] * e2[2]
            nz = e1[0] * e2[1] - e1[1] * e2[0]
            lam = _surf_norm_light(nx, ny, nz, LX, LY, LZ)
            k = max(0.0, min(1.0, ambient + diffuse * lam))

            if cmap_name:
                val = (vals[i][j] + vals[i + 1][j] + vals[i + 1][j + 1] + vals[i][j + 1]) / 4.0
                base = cmap((val - vmin) / span, cmap_name)
            else:
                base = _color(color, "#6f93c8")
            # 以 k=0.62 为中点上下拉：明暗差要够才看得出立体，
            # 以前只提亮不提暗，压上透明度就成"纯色"了
            col = shade(base, 0.85 * (k - 0.62))

            depth = (q[0][2] + q[1][2] + q[2][2] + q[3][2]) / 4.0
            out.append((depth, [(pt[0], pt[1]) for pt in q], col, opacity))
    return out


def _surface_isolines(sample: dict, spec: dict) -> list[list[tuple[float, float]]]:
    """曲面上稀疏的经纬辅助线（不是每个面片边都画，那样会糊成一片）。"""
    proj = sample["proj"]
    NU, NV = sample["nu"], sample["nv"]
    mp = spec.get("_map")
    su = int(spec.get("wire_step_u") or max(1, round(NU / 12)))
    sv = int(spec.get("wire_step_v") or max(1, round(NV / 10)))
    out: list[list[tuple[float, float]]] = []

    def line_ok(pts):
        return len(pts) > 1 and all(_finite(c) for pt in pts for c in pt)

    # 纬线：固定 u，沿 v 走
    for i in range(0, NU + 1, max(1, su)):
        pts = []
        for j in range(NV + 1):
            q = _map_pt(proj[i][j], mp)
            if _finite(q[0]) and _finite(q[1]):
                pts.append((q[0], q[1]))
        if line_ok(pts):
            out.append(pts)
    # 经线：固定 v，沿 u 走
    for j in range(0, NV + 1, max(1, sv)):
        pts = []
        for i in range(NU + 1):
            q = _map_pt(proj[i][j], mp)
            if _finite(q[0]) and _finite(q[1]):
                pts.append((q[0], q[1]))
        if line_ok(pts):
            out.append(pts)
    return out


_SCENE: dict = {}


def proj3(x, y, z) -> tuple[float, float]:
    """把三维点投到"当前 3D 场景"的二维坐标。

    在 surface3d 之后调用它，就能在同一视角/同一摆放位置下画坐标轴、
    交线、点标注——不用自己重复写投影和 box 变换。
    """
    q = _proj3(float(x), float(y), float(z),
               _SCENE.get("azim", -60.0), _SCENE.get("elev", 24.0))
    p2 = _map_pt(q, _SCENE.get("map"))
    return (p2[0], p2[1])


def curve3d(points, **kw) -> None:
    """三维特征曲线（渐近线、测地线、截面线……）：把一串 (x, y, z) 采样点
    用当前 3D 场景的视角与摆放（surface3d 的 azim/elev/box）投影成
    **一整条连续折线**。

    与 uv 网格无关：自己解出参数方程，在有效参数区间上均匀采样
    （600~1200 点），传进来就是一条连续的线——不会一段一段、断断续续。
    半透明曲面下被遮的部分照常画；越出定义域请先解析截断，或传 NaN 断开。
    """
    pts = [proj3(float(p[0]), float(p[1]), float(p[2])) for p in (points or [])]
    polyline(pts, **kw)


def _draw_isolines(fig, specs, samples) -> None:
    """淡色经纬线：压得很低，只用来交代"这是个曲面"。"""
    for spec, sample in zip(specs, samples):
        if not spec.get("wire", True):
            continue
        base = spec.get("color") or ""
        # 默认用曲面自身的深色（比纯黑柔和），没指定颜色时才跟随正文
        col = spec.get("wire_color") or (
            shade(base, -0.42) if base and not spec.get("cmap_name") else "currentColor"
        )
        op = float(spec.get("wire_opacity", 0.22))
        wd = float(spec.get("wire_width", 0.7))
        for line in _surface_isolines(sample, spec):
            fig.add_polyline([p[0] for p in line], [p[1] for p in line],
                             color=col, width=wd, opacity=op)


def _apply_box(specs: list[dict], samples: list[dict], box, azim: float, elev: float) -> None:
    """把整场投影缩放/平移到 box 指定的矩形里（保持等比例，不拉伸）。"""
    if not box:
        for spec in specs:
            spec["_map"] = None
        return
    xs, ys = [], []
    for sample in samples:
        for row in sample["proj"]:
            for q in row:
                if _finite(q[0]) and _finite(q[1]):
                    xs.append(q[0])
                    ys.append(q[1])
    if not xs or not ys:
        return
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    bx0, by0, bx1, by1 = (float(v) for v in box)
    bw, bh = max(1e-9, bx1 - bx0), max(1e-9, by1 - by0)
    sc = min(bw / max(1e-9, x1 - x0), bh / max(1e-9, y1 - y0))
    ox = bx0 + (bw - sc * (x1 - x0)) / 2
    oy = by0 + (bh - sc * (y1 - y0)) / 2
    for spec in specs:
        spec["_map"] = (sc, ox, oy, x0, y0)


def surface3d(
    f,
    u0=None,
    u1=None,
    v0=None,
    v1=None,
    *,
    nu: int = 32,
    nv: int = 64,
    azim: float = -60.0,
    elev: float = 24.0,
    cmap_name: str = "",
    color: str = "#6f93c8",
    by_z: bool = True,
    scalar=None,
    vmin: float | None = None,
    vmax: float | None = None,
    ambient: float = 0.25,
    diffuse: float = 0.75,
    light: tuple[float, float, float] = (-0.35, 0.45, 0.82),
    opacity: float = 1.0,
    cull: bool | None = None,
    wire: bool = True,
    wire_color: str = "",
    wire_width: float = 0.7,
    wire_opacity: float = 0.22,
    wire_step_u: int = 0,
    wire_step_v: int = 0,
    box=None,
) -> None:
    """画三维曲面（带光照、可选伪彩色、淡经纬辅助线）。

    单曲面：f(u,v) -> (x,y,z)，配 u0..u1 / v0..v1。
    多曲面（相交场景，推荐）：传一个列表，每项是 dict，
        [{"f": f1, "u": (0, 2*pi), "v": (0, 2*pi), "color": "#3f74c4", "opacity": .45},
         {"f": f2, "u": (0, 2*pi), "v": (-2, 2), "color": "#d98c33", "opacity": .45}]
      各曲面各自按光照上色，整层按 opacity 合成——组内明暗不会被 alpha 抹平。

    box=(x0,y0,x1,y1) 把整场摆进画布上的一块矩形：排"左边文字栏、右边立体图"
    时用它，不必再靠 xlim/ylim 硬凑。
    cmap_name 给颜色表（时按 z 或 scalar(u,v) 上色）。
    """
    fig = _ensure()
    base = {
        "nu": nu, "nv": nv, "azim": azim, "elev": elev,
        "cmap_name": cmap_name, "color": color, "by_z": by_z,
        "scalar": scalar, "vmin": vmin, "vmax": vmax,
        "ambient": ambient, "diffuse": diffuse, "light": light,
        "opacity": opacity, "cull": cull,
        "wire": wire, "wire_color": wire_color, "wire_width": wire_width,
        "wire_opacity": wire_opacity,
        "wire_step_u": wire_step_u, "wire_step_v": wire_step_v,
    }
    specs: list[dict] = []
    if isinstance(f, dict) and f.get("f"):
        # 单个 dict 形式：surface3d({"f": ..., "u": (0, 2pi), ...})
        item = f
        spec = dict(base)
        spec.update({k: v for k, v in item.items() if v is not None})
        spec["f"] = item.get("f")
        uu = item.get("u", (u0, u1))
        vv = item.get("v", (v0, v1))
        if uu is None or vv is None:
            _warn("surface3d 需要 u0/u1/v0/v1（或 dict 里给 \"u\"/\"v\"）")
            return
        spec["u"] = (float(uu[0]), float(uu[1]))
        spec["v"] = (float(vv[0]), float(vv[1]))
        specs.append(spec)
    elif isinstance(f, (list, tuple)) and f and all(isinstance(it, dict) for it in f):
        for item in f:
            spec = dict(base)
            spec.update({k: v for k, v in item.items() if v is not None})
            spec["f"] = item.get("f")
            uu = item.get("u", (u0, u1))
            vv = item.get("v", (v0, v1))
            if not spec["f"] or uu is None or vv is None:
                continue
            spec["u"] = (float(uu[0]), float(uu[1]))
            spec["v"] = (float(vv[0]), float(vv[1]))
            specs.append(spec)
    else:
        if None in (u0, u1, v0, v1):
            _warn("surface3d 需要给 u0/u1/v0/v1（或改用 dict 列表形式）")
            return
        spec = dict(base)
        spec["f"] = f
        spec["u"] = (float(u0), float(u1))
        spec["v"] = (float(v0), float(v1))
        specs.append(spec)
    if not specs:
        return

    samples = [_sample_surface(sp, azim, elev) for sp in specs]
    _apply_box(specs, samples, box, azim, elev)
    _SCENE.update(azim=azim, elev=elev, map=specs[0].get("_map"))

    translucent = any(float(sp.get("opacity", 1.0) or 1.0) < 0.995 for sp in specs)
    if not translucent:
        for sp in specs:
            sp["cull"] = True if sp.get("cull") is None else sp["cull"]

    layers: list[tuple[float, dict, list[tuple]]] = []
    for spec, sample in zip(specs, samples):
        faces = _surface_quads(sample, spec)
        if not faces:
            continue
        faces.sort(key=lambda it: -it[0])          # 远的先画
        layers.append((sum(it[0] for it in faces) / len(faces), spec, faces))
    if not layers:
        return

    if not translucent:
        flat = [(it[0], it[1], it[2]) for _m, _sp, fs in layers for it in fs]
        flat.sort(key=lambda it: -it[0])
        for _d, pts, col in flat:
            fig.add_polygon(pts, fill=col, color=col, width=0.6, fill_opacity=1.0)
    else:
        # 远处的曲面先合成，近处的后合成；每个曲面各成一层
        layers.sort(key=lambda it: it[0])
        for _m, spec, faces in layers:
            items = [{"pts": pts, "fill": col, "stroke": col, "width": 0.6}
                     for _d, pts, col, _o in faces]
            fig.add_group(items, opacity=float(spec.get("opacity", 1.0) or 1.0))

    _draw_isolines(fig, specs, samples)


def angle(vertex, p1, p2, r=26, label="", color="", width=1.6) -> None:
    """在 vertex 处画 p1-vertex-p2 的角：直角画方框，其余画弧 + 可选角度标注。"""
    vx, vy = float(vertex[0]), float(vertex[1])
    a1 = math.degrees(math.atan2(float(p1[1]) - vy, float(p1[0]) - vx))
    a2 = math.degrees(math.atan2(float(p2[1]) - vy, float(p2[0]) - vx))
    diff = (a2 - a1) % 360
    if diff > 180:
        a1, a2 = a2, a1
        diff = 360 - diff
    f = _ensure()
    if abs(diff - 90) < 1.5:
        # 直角：沿两边各取 r，再补一个方角
        ux1 = vx + r * math.cos(math.radians(a1))
        uy1 = vy + r * math.sin(math.radians(a1))
        ux2 = vx + r * math.cos(math.radians(a2))
        uy2 = vy + r * math.sin(math.radians(a2))
        corner = (ux1 + (ux2 - vx), uy1 + (uy2 - vy))
        f.add_polygon([(ux1, uy1), corner, (ux2, uy2)], color=color or "#4d6bfe",
                      width=width, closed=False)
    else:
        f.add_arc(vx, vy, r, a1, a1 + diff, color=color or "#4d6bfe", width=width)
        if label:
            mid = math.radians(a1 + diff / 2)
            rr = r * 1.45          # 偏移必须按数据单位缩放，不能加固定像素
            f.add_text(vx + rr * math.cos(mid), vy + rr * math.sin(mid),
                       label, color=color or "#4d6bfe", size=12)
    if label and abs(diff - 90) < 1.5:
        mid = math.radians(a1 + diff / 2)
        rr = r * 1.8               # 同理：直角标注贴着方角外侧
        f.add_text(vx + rr * math.cos(mid), vy + rr * math.sin(mid),
                   label, color=color or "#4d6bfe", size=12)


def fplot(fn: Callable[[float], float], a: float, b: float, n: int = 400, **kw) -> None:
    """采样函数并画折线；定义域外/极点处会断开（tan、1/x 不会连出竖线）。"""
    f = _ensure()
    xs: list[float] = []
    ys: list[float] = []
    n = max(2, min(4000, int(n)))
    for i in range(n + 1):
        x = a + (b - a) * i / n
        try:
            y = float(fn(x))
        except Exception:
            continue
        if _finite(y) and abs(y) < 1e9:
            xs.append(x)
            ys.append(y)
        else:
            # 断点：插入一个不可能的点，渲染时按有限性拆段
            xs.append(float("nan"))
            ys.append(float("nan"))
    f.add_polyline(xs, ys, **kw)


def badge(x, y, label, r: float = 0.14, color: str = "", size: float = 11.5,
          width: float = 1.3) -> None:
    """圆圈序号（① 这种效果），常用来标选边/访问顺序。"""
    c = _color(color, ACCENT)
    f = _ensure()
    f.add_circle(x, y, r, color=c, fill="none", width=width)
    f.add_text(x, y, label, color=c, size=size)


def graph(
    nodes,
    edges,
    *,
    node_size: float = 11,
    r: float | None = None,
    node_color: str = "currentColor",
    node_fill: str = "",
    edge_color: str = "#9aa0aa",
    width: float = 1.6,
    arrows: bool = False,
    labels: bool = True,
    label_pos: str = "outside",
    label_size: float = 13,
    label_gap: float = 9,
    weight_size: float = 12,
    weight_gap: float = 12,
    show_weights: bool = True,
    badge_size: float = 9.5,
    badge_gap: float = 15,
    badge_color: str = "",
    equal_axes: bool = True,
    axes: bool = False,
    margin: float = 28,
    highlight_color: str = "#e5484d",
) -> None:
    """画图论图（无向/有向、带权、高亮边、圈号顺序）。

    默认按课本插图的样子出图：不画坐标轴/刻度，节点是小实心点，
    标签、边权、圈号全部按"像素间距"摆放，所以图幅大小变化时手感一致。

    nodes: {"A": (x, y), ...} 或 [("A", x, y), ...]
    edges: [("A","B"), ("A","B",3), ("A","B",3,"#e5484d")] 或
           [("A","B",3,{"color":..., "width":..., "dash":..., "badge":1,
                        "hi":True, "label":"x"})]
    node_size / label_gap / weight_gap / badge_size / badge_gap / margin 单位都是像素；
    r 可显式指定节点半径（数据单位），不填就由 node_size 换算。
    """
    f = _ensure()
    pos: dict[str, tuple[float, float]] = {}
    if isinstance(nodes, dict):
        for k, v in nodes.items():
            try:
                pos[str(k)] = (float(v[0]), float(v[1]))
            except (TypeError, ValueError, IndexError):
                continue
    else:
        for i, item in enumerate(nodes or []):
            try:
                if len(item) == 3:
                    pos[str(item[0])] = (float(item[1]), float(item[2]))
                elif len(item) == 2:
                    pos[str(i)] = (float(item[0]), float(item[1]))
            except (TypeError, ValueError, IndexError):
                continue
    if not pos:
        return

    if equal_axes:
        f.equal = True
    if not axes:
        f.axes = False
        f.grid = False

    # ---- 定范围：先把画布留白折算成数据单位，再按最终比例换算节点半径 ----
    xs0 = [p[0] for p in pos.values()]
    ys0 = [p[1] for p in pos.values()]
    bx0, bx1 = min(xs0), max(xs0)
    by0, by1 = min(ys0), max(ys0)
    if bx1 - bx0 < 1e-9:
        bx0, bx1 = bx0 - 0.5, bx1 + 0.5
    if by1 - by0 < 1e-9:
        by0, by1 = by0 - 0.5, by1 + 0.5
    if not f.xlim:
        f.xlim = (bx0, bx1)
    if not f.ylim:
        f.ylim = (by0, by1)
    if margin > 0:
        s0 = f.data_scale() or 1.0
        pad = margin / s0
        fx0, fx1 = f.xlim
        fy0, fy1 = f.ylim
        f.xlim = (fx0 - pad, fx1 + pad)
        f.ylim = (fy0 - pad, fy1 + pad)

    scale = f.data_scale() or 1.0
    rad = float(r) if r is not None else (max(2.0, float(node_size)) / 2.0) / scale
    wgap = weight_gap / scale
    bgap = badge_gap / scale
    lgap = label_gap / scale
    brad = max(5.0, float(badge_size)) / scale

    cx = sum(xs0) / len(xs0)
    cy = sum(ys0) / len(ys0)

    for e in edges or []:
        try:
            a, b = str(e[0]), str(e[1])
            if a not in pos or b not in pos:
                continue
            w = e[2] if len(e) >= 3 else None
            opt = e[3] if len(e) >= 4 else {}
        except (TypeError, ValueError, IndexError):
            continue
        if isinstance(opt, str):
            opt = {"color": opt}
        if not isinstance(opt, dict):
            opt = {}
        col = _color(opt.get("color") or (highlight_color if opt.get("hi") else edge_color), edge_color)
        wd = float(opt.get("width") or (width * 1.7 if opt.get("hi") else width))
        dash = opt.get("dash")

        (x1, y1), (x2, y2) = pos[a], pos[b]
        dx, dy = x2 - x1, y2 - y1
        dist = math.hypot(dx, dy)
        if dist < 1e-9:
            continue
        ux, uy = dx / dist, dy / dist
        sx, sy = x1 + ux * rad, y1 + uy * rad
        tx, ty = x2 - ux * rad, y2 - uy * rad
        if arrows:
            f.add_arrow(sx, sy, tx, ty, color=col, width=wd, dash=dash)
        else:
            f.add_polyline([sx, tx], [sy, ty], color=col, width=wd, dash=dash)

        mx, my = (sx + tx) / 2, (sy + ty) / 2
        nx, ny = -uy, ux
        # 权重和圈号分居两侧，且"权重朝外"：贴着图的边缘放，读起来不挤中间
        if (mx - cx) * nx + (my - cy) * ny < 0:
            nx, ny = -nx, -ny
        wtext = opt.get("label") if opt.get("label") not in (None, "") else w
        if show_weights and wtext not in (None, ""):
            f.add_text(mx + nx * wgap, my + ny * wgap, wtext,
                       color=col if opt.get("color") else "currentColor",
                       size=weight_size)
        bd = opt.get("badge")
        if bd not in (None, ""):
            badge(mx - nx * bgap, my - ny * bgap, bd, r=brad,
                  color=badge_color or highlight_color, size=weight_size * 0.95)

    nc = _color(node_color, "currentColor")
    for name, (x, y) in pos.items():
        # 课本里的节点就是一个小实心点：无边或同色边都行，别画成大圆圈
        f.add_circle(x, y, rad, color=nc, fill=node_fill or nc, width=1.2)
        if not labels:
            continue
        if label_pos == "inside":
            f.add_text(x, y, name, size=label_size)
        else:
            vx, vy = x - cx, y - cy
            L = math.hypot(vx, vy)
            ux, uy = (vx / L, vy / L) if L > 1e-9 else (0.0, -1.0)
            f.add_text(x + ux * (rad + lgap), y + uy * (rad + lgap), name, size=label_size)


def title(s: str) -> None:
    _ensure().title = str(s or "")


def xlabel(s: str) -> None:
    _ensure().xlabel = str(s or "")


def ylabel(s: str) -> None:
    _ensure().ylabel = str(s or "")


def xlim(a, b=None) -> None:
    f = _ensure()
    f.xlim = (float(a), float(b)) if b is not None else tuple(a)


def ylim(a, b=None) -> None:
    f = _ensure()
    f.ylim = (float(a), float(b)) if b is not None else tuple(a)


def grid(on: bool = True) -> None:
    _ensure().grid = bool(on)


def legend(on: bool = True) -> None:
    _ensure()._legend = bool(on)


def equal(on: bool = True) -> None:
    _ensure().equal = bool(on)


def axis(mode: str = "equal") -> None:
    """兼容 matplotlib 的 axis('equal')；axis('off') 等同于 dp.axes(False)。"""
    m = str(mode or "").strip().lower()
    if m == "equal":
        _ensure().equal = True
    elif m in ("off", "none", False):
        _ensure().axes = False


def axes(on: bool = True) -> None:
    """显示/隐藏坐标轴。几何图、图论图、课本插图风格用 dp.axes(False)。"""
    _ensure().axes = bool(on)


# show_axes 只是更好读的别名
show_axes = axes


def caption(s: str, color: str = "") -> None:
    """图注：画在画布底部居中，像课本插图下面那行说明。"""
    f = _ensure()
    f.caption = str(s or "")
    f.caption_color = str(color or "")


def set_pending_caption(s: str) -> None:
    """执行器把 python_plot 的 caption 预置进来，figure() 自动挂上（模型没显式写图注时）。"""
    global _PENDING_CAPTION
    _PENDING_CAPTION = str(s or "")


def svg() -> str:
    s = _ensure().svg()
    _OUTPUT.append(s)
    return s


def show() -> str:
    return svg()


def savefig(*_a, **_k) -> str:
    return svg()


def take_output() -> list[str]:
    """取出本次执行产生的全部图（执行器专用）。"""
    global _OUTPUT
    out = list(_OUTPUT)
    _OUTPUT = []
    return out
