"""受限 Python 绘图执行器（python_plot 工具的后端）。

为什么要自己做一个执行器：
- 发行版是 PyInstaller onefile，进程内没有可直接启动的外部 Python 解释器，
  子进程方案在冻结包里不可用；
- 直接把模型给的代码 `exec` 出去，等于把本机交给模型。这里用三层收口：
  1. AST 白名单：只允许 import 数学/统计/dsplot，禁掉 open/eval/exec/__import__、
     以 "_" 开头的属性和一切文件/网络/进程模块；
  2. 安全内建：exec 环境的 __builtins__ 只留纯计算函数；
  3. 行级超时：sys.settrace 统计行事件，超时抛异常，避免死循环卡住界面。

这是一个"护栏"，不是对抗恶意代码的安全边界（本地单用户场景够用）；
真正需要隔离时应换成独立进程 + 系统级沙箱。
"""

from __future__ import annotations

import ast
import importlib
import io
import math
import random
import statistics
import sys
import threading
import time
import traceback
from dataclasses import dataclass, field

from . import dsplot

MAX_CODE_CHARS = 20_000
MAX_AST_NODES = 30_000
MAX_FIGURES = 6
MAX_STDOUT = 4_000
DEFAULT_TIMEOUT = 12.0

ALLOWED_MODULES = {
    "math", "cmath", "random", "statistics", "json", "itertools",
    "functools", "decimal", "fractions", "dsplot", "dsvis",
}

# 模型条件反射会 import 这些：不静默失败，而是直接给出可照做的替代写法
UNAVAILABLE_MODULES = {"matplotlib", "numpy", "scipy", "pandas", "PIL", "seaborn", "plotly"}
UNAVAILABLE_HINT = (
    "沙箱里没有 {root}。请改用内置的 dsplot：\n"
    "  import dsplot as dp\n"
    "  dp.canvas(720, 460)      # 自由画布，左上角 (0,0)，y 向下\n"
    "  dp.line / dp.path / dp.circle / dp.rect / dp.text / dp.arrow 都是图元，坐标自己算\n"
    "  需要坐标轴的图：dp.figure(xlim=(a,b), ylim=(c,d)); dp.plot(xs, ys)"
)

BANNED_NAMES = {
    "eval", "exec", "compile", "open", "input", "__import__", "globals", "locals",
    "vars", "getattr", "setattr", "delattr", "breakpoint", "exit", "quit", "help",
    "memoryview", "type", "object", "super", "classmethod", "staticmethod",
    "property", "dir", "file",
}


TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "python_plot",
        "description": (
            "用 Python 在矢量画布上精确作图，图会直接显示在回复里。"
            "不要贴代码、不要输出 SVG 源码，也不要只用文字描述图形。\n"
            "适用：需要坐标的东西——函数图像、定量曲线、精确几何、受力分析、电路、光路、"
            "分子结构、图论。流程图/状态机/时序/组织关系这类结构图**不要**用本工具，"
            "直接用 ```mermaid 代码块更合适。\n"
            "画布只有坐标和图元，没有预设的\"图类\"，都由你自己算坐标组合出来。\n"
            "  import dsplot as dp\n"
            "  dp.canvas(720, 460)      # 自由画布：左上角 (0,0)，y 向下\n"
            "  dp.figure(width=640, height=420, xlim=None, ylim=None, axes=True, "
            "grid=True, equal=False, title='', xlabel='', ylabel='', caption='')\n"
            "图元（坐标都是数据坐标，矢量、缩放不糊）：\n"
            "  dp.line(x1,y1,x2,y2, width=1.6, dash='6 4', color='')\n"
            "  dp.polyline([(x,y),...]) / dp.path([('M',x,y),('L',x,y),('Q',cx,cy,x,y),"
            "('C',c1x,c1y,c2x,c2y,x,y),('Z',)])\n"
            "  dp.circle(cx,cy,r) / dp.ellipse(cx,cy,rx,ry) / dp.arc(cx,cy,r,a1,a2)\n"
            "  dp.polygon([(x,y),...], fill='', fill_opacity=0.2) / dp.rect(x,y,w,h)\n"
            "  dp.polygon(pts, fill=c, edge=False)   # 不描边：曲面拼面时无缝\n"
            "  dp.arrow(x1,y1,x2,y2)    # 带箭头：力、速度、光路、向量\n"
            "  dp.dot(x,y,r=3.5)        # 小圆点，半径按像素算\n"
            "  dp.text(x,y,'T_1=mg\\\\sin\\\\theta', size=13, anchor='middle', rotate=0)\n"
            "    文本支持 _下标 ^上标 与 \\\\alpha \\\\theta \\\\times \\\\le \\\\Sigma 等写法\n"
            "    要真正的 LaTeX 排版（分式、根号、积分上下限）就写成 $...$，例如\n"
            "    dp.text(x, y, '$S=\\\\int_1^3 (4x-x^2-3)\\\\,dx=\\\\frac{4}{3}$')，标题/轴名/图注同样支持\n"
            "  dp.angle(顶点, 边1点, 边2点, label='60°')   # 角度弧/直角方框\n"
            "数据图（需要坐标轴与刻度时）：\n"
            "  dp.fplot(lambda x: x*x, -3, 3) / dp.plot(xs, ys) / dp.scatter(xs, ys) / dp.bar(xs, ys)\n"
            "  dp.hline(y) / dp.vline(x) / dp.legend() / dp.grid(True)\n"
            "  dp.hline(y, x0, x1) / dp.vline(x, y0, y1) 只画一段（辅助线、尺寸线）\n"
            "  dp.axes(False) 隐藏坐标轴；dp.equal() 等比例；dp.caption('图注')\n"
            "图论：dp.graph({'A':(x,y),...}, [('A','B',权值,{'hi':True,'badge':1})])\n"
            "三维曲面（**推荐用这个**，省事且稳）：\n"
            "  dp.surface3d(f, u0, u1, v0, v1, nu=36, nv=72, azim=-60, elev=24,\n"
            "               cmap_name='viridis', color='#6f93c8', scalar=None,\n"
            "               opacity=1.0, wire=False)\n"
            "    f(u,v) 返回 (x,y,z)；给了 cmap_name 按 z 伪彩色，给了 scalar(u,v) 按它上色（如高斯曲率）\n"
            "    内部已做背面剔除、深度排序、光照、补缝，不用自己拼四边形\n"
            "  只有非参数化网格/局部透明等特殊情况，才用 dp.project 手工连面：\n"
            "  dp.project(x,y,z, azim=-60, elev=22) 把 3D 点投影成 2D\n"
            "  dp.curve3d([(x,y,z),...]) 把一串 3D 采样点按当前视角投成一条连续折线\n"
            "  dp.cmap(t, 'viridis'|'coolwarm'|'blues'|'gray'|'plasma')  标量→颜色\n"
            "  dp.shade('#3366cc', 0.4) 光照提亮 / (-0.4) 压暗；dp.mix(c1,c2,t) 两色插值\n"
            "  曲面三种画法（**默认第 2 种**，另外两种只在用户明确要求时才用）：\n"
            "   1) 线框：只连经纬线，dp.polyline；用来看拓扑/网格结构\n"
            "   2) 实体（默认）：surface3d 内部逐块 fill + 面法向光照 + 深度排序——视觉最好\n"
            "   3) 等高面/伪彩色：按高度 z 或高斯曲率 K 分档，用 dp.cmap 填成色带"
            "（微分几何常用），可再叠等高线\n"
            "  实体/等高面务必背面剔除（surface3d 已内置）；细分适度即可，太少见硬边。\n"
            "\n"
            "  曲面与几何图只有三条判断标准，具体参数（颜色、透明度、采样密度、视角、"
            "要不要分区、图例放哪）全部由你按题目自己定，没有固定配方：\n"
            "   · 视觉——实体曲面半透明、柔和光照、颜色低饱和；uv 网格弱化只作辅助；"
            "特征曲线醒目加粗、配色区分明显；复杂对象可自行分区（主视图搭配辅助截面/投影，"
            "box 摆放、paragraph 排说明）；标签公式一律 $...$，图例放空白处；"
            "视角选能突出核心几何特征的。\n"
            "   · 严谨——渐近线、测地线、截面线这类特征曲线按它自己的参数方程独立采样、"
            "整条连续画出（curve3d 一次投一条线），不依附 uv 网格、不按可见性切成段——"
            "数学上一条不断的线，画出来就不能断断续续；参数方程、范围、基本形式、曲率等"
            "数学内容按需保留、排版规整；图例含义与几何定义一致。\n"
            "   · 性能——矢量 SVG、无窗口；采样够用就好，精度与流畅兼顾，不盲目超高密度。\n"
            "  （数据图默认 x 轴从 0 到 720、y 轴从 460 到 0 是像素向下的；dp.canvas 已设好）\n"
            "收尾：dp.show() 必须调用，一题最多 6 张。"
            "图默认排在回复末尾；想插到正文某处，就在那句话后面写 {{plot:1}}（编号见执行结果）。"
            "只能 import math/cmath/random/statistics/json/itertools/functools/decimal/fractions/dsplot；"
            "禁止文件、网络、系统调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "完整可运行的 Python 绘图代码，末尾必须调用 dp.show()",
                },
                "caption": {
                    "type": "string",
                    "description": (
                        "图注：一句通顺的话，说明图画的是什么、各部分含义（不是术语堆叠）。"
                        "里面的公式必须用 $...$ 包起来，例如 "
                        "'曲面 $z=e^{-x^2-y^2}$ 与平面 $z=0.5$ 的截线'；"
                        "不包 $ 会按纯文本显示。"
                    ),
                },
            },
            "required": ["code"],
        },
    },
}


VISER_TOOL_SPEC = {
    "type": "function",
    "function": {
        "name": "python_viser",
        "description": (
            "用 Python 生成一个**可交互**的 2D/3D 几何视图，直接嵌在回复里："
            "用户能拖拽旋转、滚轮缩放，拖动滑块/输入框改参数会立即重绘；"
            "还能用 dv.drag_point 放鼠标直接拖动的点、用 constrain 把点约束在曲线/曲面上"
            "（几何画板的「点在线上」）、用 dv.track 留下运动轨迹、给滑块加自动播放。"
            "适用：曲面、交线、渐近线/测地线/截面线、参数族、轨迹/包络、"
            "任何需要调参数或拖点观察变化的几何对象。"
            "流程图/关系图用 ```mermaid；只要一张静态精确图用 python_plot。\n"
            "画布只有通用图元，没有预设的图类，坐标和构图都由你自己算：\n"
            "  import dsvis as dv\n"
            "  dv.canvas(mode='3d', caption='图注')   # '2d' 或 '3d'\n"
            "  dv.view(azim=-60, elev=20)            # 选能突出核心几何特征的视角\n"
            "  t = dv.param('参数名', 初值, 下限, 上限, 步长)   # 滑块；kind='input' 用输入框\n"
            "  dv.surface(f, (u0,u1), (v0,v1), nu=..., nv=..., color=..., opacity=...,\n"
            "             wire=..., scalar=..., cmap=...)   # f(u,v) 返回 (x,y,z)\n"
            "  dv.curve3d([(x,y,z),...], color=..., width=...)  # 特征曲线整条连续画\n"
            "  dv.line2d([(x,y),...]) / dv.plot2d(f, x0, x1)     # 2D 图元\n"
            "  dv.points3d([...]) / dv.text('节点名', (x,y,z), color='#...')  # text 贴在图上；label 走下方公式栏\n"
            "  dv.label('$...$', position=(x,y,z)) / dv.panel('$...$')\n"
            "  P = dv.dragged('P', default=(x,y,z))  # 可拖点的当前位置，首帧用 default\n"
            "  dv.drag_point(P, name='P')            # 放一个鼠标能直接拖的红点；拖后 P 自动更新并重绘\n"
            "  dv.drag_point(P, name='P', constrain=lambda x,y,z: (...))  # 可选：投到曲线/曲面/格点\n"
            "  dv.drag_point(P, name='A', clickable=True)  # 点一下分支展开/收起\n"
            "  if dv.toggled('A', default=True): ...     # 读开合状态，决定画哪些子节点\n"
            "  dv.track('P', max_points=400)         # 记录拖动/调参扫过的路径（locus），自动画淡轨迹\n"
            "  dv.param('t', 0, 0, 6.28, 0.02, animate=True, speed=30)  # 滑块加播放/暂停按钮\n"
            "  dv.show()   # 必须调用\n"
            "凡是想让用户用鼠标直接抓着改的量（如极点、切点、控制点），用 drag_point 而不是滑块；"
            "滑块适合标量参数区间。要像几何画板那样「点始终在线上/圆上」，给 drag_point 传 "
            "constrain 投影函数，投影公式按题目自己写（没有预设约束类型）；"
            "想看运动路径或包络就 track。两者可同时用，拖动与滑块走同一套即时重绘。\n"
            "树形/思维导图：节点用 drag_point（可拖动位置，也可 clickable 点击）+ dv.text 贴节点名，"
            "连线用 line2d/curve3d，分支展开由 toggled 状态决定；"
            "布局、层级、配色、连线样式全都由你自己按题目设计，没有内置导图模板。\n"
            "标注、图例和图注里的数学符号一律写成 $...$，由 KaTeX 排版；"
            "标注里的数值写成 f-string（如 f'$|AB|={d:.3f}$'），拖点或调参时数字自动更新。\n"
            "曲面与几何图只有三条判断标准，具体颜色、透明度、采样密度、视角、"
            "要不要分区、图例放哪，全部由你自己按题目定，没有固定配方：\n"
            "   · 视觉——实体曲面半透明、柔和光照、低饱和；参数网格弱化只作辅助；"
            "特征曲线醒目加粗、配色区分明显；复杂对象可自行分区、图例放空白处。\n"
            "   · 严谨——渐近线、测地线、截面线按自身参数方程独立采样、整条连续画出，"
            "不依附参数网格、不按可见性切成段——数学上一条不断的线，画出来就不能断断续续；"
            "参数方程、范围、基本形式、曲率等数学内容按需保留；图例含义与几何定义一致。\n"
            "   · 性能——采样够用就好，精度与流畅兼顾，不盲目超高密度。\n"
            "参数变化时同一段代码会带着新参数重跑，所以代码要纯计算、不依赖外部状态。"
            "只能 import math/cmath/random/statistics/json/itertools/functools/decimal/"
            "fractions/dsplot/dsvis；禁止文件、网络、系统调用。"
        ),
        "parameters": {
            "type": "object",
            "properties": {
                "code": {
                    "type": "string",
                    "description": "完整可运行的 Python 代码，末尾必须调用 dv.show()",
                },
                "caption": {
                    "type": "string",
                    "description": "图注：一句通顺的话说明图画的是什么；公式用 $...$ 包起来。",
                },
            },
            "required": ["code"],
        },
    },
}


@dataclass
class PlotResult:
    svgs: list[str] = field(default_factory=list)
    stdout: str = ""
    error: str = ""
    elapsed_ms: int = 0
    caption: str = ""

    @property
    def ok(self) -> bool:
        return bool(self.svgs) and not self.error

    def tool_text(self) -> str:
        """返回给模型看的执行结果（不是给用户看的）。"""
        head = self.caption.strip()
        if self.error:
            msg = f"绘图失败：{self.error}"
            if self.stdout.strip():
                msg += f"\n输出：{self.stdout.strip()[:800]}"
            msg += "\n请修正代码后重新调用 python_plot。"
            return msg
        if not self.svgs:
            msg = "代码执行成功，但没有产生图。请在末尾调用 dp.show()。"
            if self.stdout.strip():
                msg += f"\n输出：{self.stdout.strip()[:800]}"
            return msg
        msg = f"已生成 {len(self.svgs)} 张图，用户已经在回复里看到了。"
        if head:
            msg += f"图注：{head}。"
        msg += "请直接用文字说明结论，不要重复贴代码或 SVG。"
        if self.stdout.strip():
            msg += f"\n输出：{self.stdout.strip()[:800]}"
        return msg


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    root = str(name).split(".")[0]
    if root == "dsplot":
        return dsplot
    if root == "dsvis":
        from . import dsvis
        return dsvis
    if root in UNAVAILABLE_MODULES:
        raise ImportError(UNAVAILABLE_HINT.format(root=root))
    if root not in ALLOWED_MODULES:
        raise ImportError(f"沙箱不允许导入模块：{name}")
    return importlib.import_module(name)


def _safe_builtins() -> dict:
    import builtins

    allowed = [
        "abs", "all", "any", "bool", "chr", "dict", "divmod", "enumerate", "filter",
        "float", "format", "frozenset", "hex", "int", "isinstance", "iter", "len",
        "list", "map", "max", "min", "oct", "ord", "pow", "range", "repr", "reversed",
        "round", "set", "slice", "sorted", "str", "sum", "tuple", "zip",
        "Exception", "ValueError", "TypeError", "ZeroDivisionError", "IndexError",
        "KeyError", "ArithmeticError", "AttributeError", "StopIteration", "AssertionError",
        "RuntimeError", "NameError", "True", "False", "None",
    ]
    out = {k: getattr(builtins, k) for k in allowed if hasattr(builtins, k)}
    out["__import__"] = _guarded_import
    out["print"] = None  # 由执行环境替换为采集器
    return out


def validate(code: str) -> ast.Module | None:
    """AST 白名单校验；不合规返回 None（错误信息通过异常抛出）。"""
    if len(code) > MAX_CODE_CHARS:
        raise ValueError(f"代码过长（{len(code)} 字符，上限 {MAX_CODE_CHARS}）")
    tree = ast.parse(code, filename="<python_plot>", mode="exec")
    nodes = 0
    for node in ast.walk(tree):
        nodes += 1
        if nodes > MAX_AST_NODES:
            raise ValueError("代码结构过于复杂，请精简")

        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in UNAVAILABLE_MODULES:
                    raise ValueError(UNAVAILABLE_HINT.format(root=root))
                if root not in ALLOWED_MODULES:
                    raise ValueError(f"不允许导入模块：{alias.name}")
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").split(".")[0]
            if node.level:
                raise ValueError("不允许相对导入")
            if mod in UNAVAILABLE_MODULES:
                raise ValueError(UNAVAILABLE_HINT.format(root=mod))
            if mod not in ALLOWED_MODULES:
                raise ValueError(f"不允许导入模块：{node.module}")
        elif isinstance(node, ast.Name):
            if node.id in BANNED_NAMES:
                raise ValueError(f"不允许使用：{node.id}")
        elif isinstance(node, ast.Attribute):
            if node.attr.startswith("_"):
                raise ValueError(f"不允许访问私有属性：{node.attr}")
        elif isinstance(node, ast.Global):
            raise ValueError("不允许使用 global")
    return tree


def run(code: str, *, timeout: float = DEFAULT_TIMEOUT, caption: str = "") -> PlotResult:
    """执行模型给的绘图代码，返回生成的 SVG 列表。"""
    started = time.perf_counter()
    result = PlotResult(caption=str(caption or ""))
    buf = io.StringIO()

    def _print(*args, sep=" ", end="\n", **_kw):
        if buf.tell() < MAX_STDOUT:
            buf.write(sep.join(str(a) for a in args) + end)

    dsplot.reset()
    # 图注预置进去：模型没在 figure(caption=...) 里写，也会自动贴在图下方
    dsplot.set_pending_caption(result.caption)
    env: dict = {
        "__builtins__": _safe_builtins(),
        "__name__": "__plot__",
        "math": math,
        "random": random,
        "statistics": statistics,
        "dsplot": dsplot,
        "dp": dsplot,
        "plt": dsplot,
    }
    env["__builtins__"]["print"] = _print

    try:
        tree = validate(code)
        assert tree is not None
        code_obj = compile(tree, "<python_plot>", "exec")

        deadline = time.monotonic() + max(1.0, float(timeout))
        ticks = [0]

        def tracer(frame, event, arg):
            if event == "line":
                ticks[0] += 1
                if (ticks[0] & 1023) == 0 and time.monotonic() > deadline:
                    raise TimeoutError(f"绘图代码执行超过 {timeout:.0f} 秒，已中断")
            return tracer

        old_trace = sys.gettrace()
        sys.settrace(tracer)
        try:
            exec(code_obj, env, env)  # noqa: S102 —— 已过 AST 白名单 + 超时护栏
        finally:
            sys.settrace(old_trace)

        svgs = dsplot.take_output()
        for msg in dsplot.take_warnings():
            buf.write(f"\n注意：{msg}")
        if len(svgs) > MAX_FIGURES:
            svgs = svgs[:MAX_FIGURES]
            buf.write(f"\n（图太多，只保留前 {MAX_FIGURES} 张）")
        result.svgs = svgs
    except TimeoutError as exc:
        result.error = str(exc)
    except SyntaxError as exc:
        result.error = f"语法错误：第 {exc.lineno} 行 {exc.msg}"
    except Exception as exc:  # noqa: BLE001
        # 只回传最后两帧，够模型定位问题又不至于刷屏
        tb = traceback.format_exc(limit=2).strip().splitlines()
        result.error = f"{type(exc).__name__}: {exc}" + ("\n" + "\n".join(tb[-3:]) if tb else "")
    finally:
        dsplot.reset()
        result.stdout = buf.getvalue()[:MAX_STDOUT]
        result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


@dataclass
class ViserResult:
    """python_viser 的执行结果：URL 交给前端上屏，code 用于重启后恢复。"""

    url: str = ""
    code: str = ""
    caption: str = ""
    stdout: str = ""
    error: str = ""
    elapsed_ms: int = 0

    @property
    def ok(self) -> bool:
        return bool(self.url) and not self.error

    def to_dict(self) -> dict:
        return {"url": self.url, "code": self.code, "caption": self.caption}

    def tool_text(self) -> str:
        if self.error:
            msg = f"交互绘图失败：{self.error}"
            if self.stdout.strip():
                msg += f"\n输出：{self.stdout.strip()[:800]}"
            msg += "\n请修正代码后重新调用 python_viser。"
            return msg
        msg = "已生成可交互视图，用户已经在回复里看到：可拖拽旋转、滚轮缩放，滑块改参数会即时重绘。"
        if self.caption.strip():
            msg += f"图注：{self.caption.strip()}。"
        msg += "请直接用文字说明结论，不要重复贴代码。"
        if self.stdout.strip():
            msg += f"\n输出：{self.stdout.strip()[:800]}"
        return msg


_EXEC_LOCK = threading.RLock()


def run_interactive(
    code: str,
    *,
    caption: str = "",
    timeout: float = DEFAULT_TIMEOUT,
    params: dict | None = None,
    figure=None,
    quick: bool = False,
) -> ViserResult:
    """执行模型给的交互场景代码；滑块/拖动时由 ViserFigure 用新参数再次调用本函数。

    quick=True 只更新几何节点，不删网格、控件、面板和拖拽手柄——拖动过程中
    手柄必须活着，否则 Viser 会立刻结束手势，画面就会一顿一顿。
    """
    from . import dsvis, viser_channel

    started = time.perf_counter()
    result = ViserResult(code=str(code or ""), caption=str(caption or ""))
    buf = io.StringIO()

    def _print(*args, sep=" ", end="\n", **_kw):
        if buf.tell() < MAX_STDOUT:
            buf.write(sep.join(str(a) for a in args) + end)

    with _EXEC_LOCK:
        dsvis.reset(params)
        env: dict = {
            "__builtins__": _safe_builtins(),
            "__name__": "__viser__",
            "math": math,
            "random": random,
            "statistics": statistics,
            "dsvis": dsvis,
            "dv": dsvis,
        }
        env["__builtins__"]["print"] = _print
        try:
            tree = validate(result.code)
            assert tree is not None
            code_obj = compile(tree, "<python_viser>", "exec")
            deadline = time.monotonic() + max(1.0, float(timeout))
            ticks = [0]

            def tracer(frame, event, arg):
                if event == "line":
                    ticks[0] += 1
                    if (ticks[0] & 1023) == 0 and time.monotonic() > deadline:
                        raise TimeoutError(f"交互绘图代码执行超过 {timeout:.0f} 秒，已中断")
                return tracer

            old_trace = sys.gettrace()
            sys.settrace(tracer)
            try:
                exec(code_obj, env, env)  # noqa: S102 —— AST 白名单 + 超时护栏
            finally:
                sys.settrace(old_trace)

            scene = dsvis.current()
            if not scene.shown:
                raise ValueError("代码末尾必须调用 dv.show()，否则交互视图不会出现")
            if figure is None:
                figure = viser_channel.get_figure(
                    result.code, result.caption, dsvis.param_values()
                )
            figure.rebuild_fn = lambda c, p, f, quick=False: run_interactive(
                c, caption=result.caption, params=p, figure=f, timeout=timeout, quick=quick
            )
            figure.render(scene, quick=quick)
            result.url = figure.url
        except TimeoutError as exc:
            result.error = str(exc)
        except SyntaxError as exc:
            result.error = f"语法错误：第 {exc.lineno} 行 {exc.msg}"
        except Exception as exc:  # noqa: BLE001
            tb = traceback.format_exc(limit=2).strip().splitlines()
            result.error = f"{type(exc).__name__}: {exc}" + ("\n" + "\n".join(tb[-3:]) if tb else "")
        finally:
            result.stdout = buf.getvalue()[:MAX_STDOUT]
            result.elapsed_ms = int((time.perf_counter() - started) * 1000)
    return result


def revive_interactive(item: dict) -> dict:
    """重启后按保存的代码恢复交互服务；失败时原样返回，不让历史渲染崩掉。"""
    from . import viser_channel

    try:
        code = str(item.get("code") or "")
        caption = str(item.get("caption") or "")
        if not code.strip():
            return dict(item)
        figure = viser_channel.get_figure(code, caption)
        if not figure.rebuild_fn:
            figure.rebuild_fn = lambda c, p, f, quick=False: run_interactive(
                c, caption=caption, params=p, figure=f, quick=quick
            )
            run_interactive(code, caption=caption, figure=figure)
        return {"url": figure.url, "code": code, "caption": caption}
    except Exception:  # noqa: BLE001
        return dict(item)
