"""ModLens 识图桥接 —— 给纯文本模型外挂视觉。

对标 dsh 的 @liustack/modlens：把图片交给一个多模态视觉引擎读取，
产出「结构化证据」（概要 / OCR 全文 / 版面区域 / 实体 / 关系 / 不确定性），
再把证据作为文本注入对话，让纯文本模型（deepseek-v4-pro 等）也能"看懂"图片。

设计要点：
- 模型能力分流：原生支持 vision 的模型（deepseek-flash）直接走官方 image_url base64，
  不经过本模块；纯文本模型才启用 ModLens。
- 视觉后端可切换：
    * deepseek   复用当前 API Key 调 deepseek-flash 的 vision（零额外配置，默认）
    * openai     任意 OpenAI 兼容视觉端点（baseUrl/apiKey/model，对标 modlens 的 openai 插槽）
- 结构化结果稳定解析：优先解析 JSON，失败则回退为纯文本证据，绝不把图片"吞掉"。
- 只依赖 requests（项目已有），不引入新依赖，离线可打包。
"""

from __future__ import annotations

import base64
import json
import mimetypes
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .client import DeepSeekClient
from .config import Config
from .errors import DSException

# 原生支持视觉的模型前缀。只有"明确确认"支持 vision 才跳过 ModLens，
# 与 dsh-modlens 的 "only a model its metadata positively confirms text-only is taken over"
# 保持一致的保守策略：未在列表里的模型一律当作纯文本走 ModLens。
VISION_MODEL_PREFIXES = ("deepseek-flash",)

# 视觉后端标识
BACKEND_DEEPSEEK = "deepseek"
BACKEND_OPENAI = "openai"
BACKENDS = (BACKEND_DEEPSEEK, BACKEND_OPENAI)

IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
MAX_IMAGE_BYTES = 20 * 1024 * 1024

# 让视觉引擎产出结构化证据的提示词。要求严格 JSON，便于稳定解析。
VISION_PROMPT = """你是一个图像证据提取器（ModLens vision bridge）。请仔细读取这张图片，只输出一个 JSON 对象，不要有任何额外文字、不要用 markdown 代码块包裹。

JSON 字段（全部必填，没有内容用空字符串或空数组）：
{
  "summary": "图片整体内容的客观描述，2-4 句",
  "ocr": "图片中所有可见文字的完整转录，按阅读顺序，保留换行",
  "layout": [{"region": "区域名称，如 标题/左栏/表格/按钮", "text": "该区域文字或内容", "order": 1}],
  "entities": ["关键实体：人名、产品名、错误码、数值等"],
  "relations": ["实体之间的关系或流程步骤"],
  "uncertainty": "无法辨认或不确定的部分；没有则写 无"
}

要求：只描述你真实看到的内容，不要推测或编造。文字转录要逐字准确。"""


@dataclass
class VisionEvidence:
    """一次图片读取的结构化证据。"""

    summary: str = ""
    ocr: str = ""
    layout: list[dict] = field(default_factory=list)
    entities: list[str] = field(default_factory=list)
    relations: list[str] = field(default_factory=list)
    uncertainty: str = ""
    backend: str = ""
    model: str = ""
    attempts: list[str] = field(default_factory=list)

    def to_prompt_text(self) -> str:
        """转成注入对话的结构化文本（给纯文本模型读）。"""
        lines = ["[ModLens 识图结果 · 结构化证据]", f"视觉引擎：{self.backend} / {self.model}"]
        lines.append(f"概要：{self.summary or '（无）'}")
        if self.ocr:
            lines.append("图片文字转录（OCR）：\n" + self.ocr)
        if self.layout:
            lines.append("版面区域（按阅读顺序）：")
            for r in sorted(self.layout, key=lambda x: _safe_order(x)):
                name = str(r.get("region") or "区域")
                text = str(r.get("text") or "")
                lines.append(f"  - {name}：{text}")
        if self.entities:
            lines.append("关键实体：" + "、".join(str(e) for e in self.entities))
        if self.relations:
            lines.append("关系 / 流程：" + "；".join(str(r) for r in self.relations))
        if self.uncertainty and self.uncertainty not in ("无", "没有", "none", "N/A"):
            lines.append("不确定性：" + str(self.uncertainty))
        if self.attempts and len(self.attempts) > 1:
            lines.append("引擎尝试：" + " → ".join(self.attempts))
        return "\n".join(lines)


def _safe_order(region: dict) -> int:
    try:
        return int(region.get("order") or 0)
    except (TypeError, ValueError):
        return 0


def is_image(path: str | Path) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTS


def model_supports_vision(model: str) -> bool:
    """模型是否原生支持视觉。只有明确命中白名单才返回 True。"""
    m = str(model or "").strip().lower()
    return any(m.startswith(p) for p in VISION_MODEL_PREFIXES)


def should_use_modlens(cfg: Config, model: str) -> bool:
    """按配置与模型能力判断是否走 ModLens。

    优先级：强制开关 > 总开关 > 模型能力。
    - force=True：所有模型都走 ModLens（覆盖原生视觉通道）
    - enabled=False 且非 force：任何模型都不走 ModLens
    - 默认：仅纯文本模型走 ModLens，原生 vision 模型直传
    """
    force = bool(getattr(cfg, "modlens_force", False))
    if force:
        return True
    if not bool(getattr(cfg, "modlens_enabled", True)):
        return False
    return not model_supports_vision(model)


def image_data_uri(path: str | Path) -> str:
    """本地图片转 data URI（含精确 mime）。"""
    p = Path(path)
    mime = mimetypes.guess_type(p.name)[0] or "image/png"
    raw = p.read_bytes()
    return f"data:{mime};base64,{base64.b64encode(raw).decode('ascii')}"


def _resolve_backend(cfg: Config) -> str:
    b = str(getattr(cfg, "modlens_backend", BACKEND_DEEPSEEK) or BACKEND_DEEPSEEK)
    return b if b in BACKENDS else BACKEND_DEEPSEEK


def _parse_evidence(text: str, *, backend: str, model: str, attempts: list[str]) -> VisionEvidence:
    """从视觉引擎输出解析证据：优先 JSON，失败回退纯文本。"""
    raw = (text or "").strip()
    ev = VisionEvidence(backend=backend, model=model, attempts=list(attempts))
    if not raw:
        ev.summary = "（视觉引擎未返回内容）"
        return ev
    # 去掉可能的代码块围栏
    cleaned = raw
    if cleaned.startswith("```"):
        cleaned = cleaned.split("\n", 1)[-1]
        if cleaned.rstrip().endswith("```"):
            cleaned = cleaned.rstrip()[:-3]
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            ev.summary = str(obj.get("summary") or "")
            ev.ocr = str(obj.get("ocr") or "")
            layout = obj.get("layout") or []
            ev.layout = [r for r in layout if isinstance(r, dict)] if isinstance(layout, list) else []
            ents = obj.get("entities") or []
            ev.entities = [str(e) for e in ents] if isinstance(ents, list) else []
            rels = obj.get("relations") or []
            ev.relations = [str(r) for r in rels] if isinstance(rels, list) else []
            ev.uncertainty = str(obj.get("uncertainty") or "")
            return ev
    except (ValueError, TypeError):
        pass
    # 回退：整段当 OCR 文本，至少不丢信息
    ev.ocr = raw
    ev.summary = raw[:120]
    return ev


def _call_vision_api(
    *,
    base_url: str,
    api_key: str,
    model: str,
    data_uri: str,
    client: DeepSeekClient,
    label: str,
) -> str:
    """调用一个 OpenAI 兼容的 vision chat 接口，返回 content 文本。"""
    payload = {
        "model": model,
        "messages": [
            {"role": "user", "content": [
                {"type": "text", "text": VISION_PROMPT},
                {"type": "image_url", "image_url": {"url": data_uri}},
            ]},
        ],
        "stream": False,
        "temperature": 0,
        "max_tokens": 2048,
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    url = base_url.rstrip("/") + "/chat/completions"
    resp = client.session.post(
        url, json=payload, headers=headers,
        timeout=(15, 90), proxies=client.cfg.proxies(),
    )
    if resp.status_code >= 400:
        raise DSException(f"视觉引擎 {label} 返回 HTTP {resp.status_code}", code="vision_http")
    obj = resp.json()
    choices = obj.get("choices") or [{}]
    message = choices[0].get("message") or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        # 有些端点返回 part 数组
        content = "".join(
            str(p.get("text") or "") for p in content
            if isinstance(p, dict) and p.get("type") == "text"
        )
    return str(content)


def read_image(client: DeepSeekClient, cfg: Config, path: str | Path) -> VisionEvidence:
    """读取图片，产出结构化证据。

    按 cfg.modlens_backend 选择视觉后端；失败时尝试备用后端（故障不静默，attempts 记录）。
    """
    p = Path(path)
    if not p.exists() or not p.is_file():
        raise DSException(f"图片不存在：{p}", code="file_not_found")
    if p.stat().st_size > MAX_IMAGE_BYTES:
        raise DSException("图片过大（上限 20MB）", code="image_too_large")
    uri = image_data_uri(p)

    backend = _resolve_backend(cfg)
    attempts: list[str] = []

    # 构造尝试顺序：首选后端 + 备用（DeepSeek 与 OpenAI 兼容互为兜底，
    # 只有备用端点配置齐全时才加入）
    plan: list[tuple[str, str, str, str]] = []
    ds_model = "deepseek-flash"
    if backend == BACKEND_DEEPSEEK:
        plan.append((BACKEND_DEEPSEEK, cfg.base_url, cfg.api_key, ds_model))
        ob, ou, ok, om = _openai_config(cfg)
        if ok and ou and om:
            plan.append((BACKEND_OPENAI, ou, ok, om))
    else:
        ob, ou, ok, om = _openai_config(cfg)
        if ok and ou and om:
            plan.append((BACKEND_OPENAI, ou, ok, om))
        if cfg.api_key:
            plan.append((BACKEND_DEEPSEEK, cfg.base_url, cfg.api_key, ds_model))

    if not plan:
        raise DSException("没有可用的视觉引擎：请配置 API Key 或 OpenAI 兼容端点", code="no_vision_backend")

    last_err: Exception | None = None
    for name, base, key, model in plan:
        attempts.append(name)
        try:
            text = _call_vision_api(
                base_url=base, api_key=key, model=model,
                data_uri=uri, client=client, label=name,
            )
            return _parse_evidence(text, backend=name, model=model, attempts=attempts)
        except Exception as exc:  # noqa: BLE001  多后端故障切换，逐个尝试
            last_err = exc
    raise DSException(
        f"所有视觉引擎均失败（{' → '.join(attempts)}）：{last_err}",
        code="vision_failed",
    )


def _openai_config(cfg: Config) -> tuple[str, str, str, str]:
    backend = str(getattr(cfg, "modlens_backend", BACKEND_DEEPSEEK) or BACKEND_DEEPSEEK)
    base = str(getattr(cfg, "modlens_base_url", "") or "").strip()
    key = str(getattr(cfg, "modlens_api_key", "") or "").strip()
    model = str(getattr(cfg, "modlens_model", "") or "").strip()
    # 自定义端点通常在 modlens_openai_* 里配置，与"当前选中的后端"无关，
    # 这样切到 deepseek 后端时仍能保留自定义端点作为兜底。
    custom_base = str(getattr(cfg, "modlens_openai_base_url", "") or "").strip()
    custom_key = str(getattr(cfg, "modlens_openai_api_key", "") or "").strip()
    custom_model = str(getattr(cfg, "modlens_openai_model", "") or "").strip()
    base = custom_base or base
    key = custom_key or key
    model = custom_model or model
    return backend, base, key, model
