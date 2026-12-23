"""Viser 侧的自包含 KaTeX 标注面板。

Viser 的 add_html 只是把字符串塞进 React 的 innerHTML，普通 <script> 不会执行，
所以用 iframe srcdoc 承载一份完整的离线文档：KaTeX 的 JS/CSS 以 data URI 内嵌，
公式在 iframe 内排版。整个页面只注入一份，所有标注都在这块面板里。
"""

from __future__ import annotations

import base64
import html
import json
import sys
from pathlib import Path


def _katex_dir() -> Path:
    local = Path(__file__).resolve().parent.parent / "ui" / "vendor" / "katex"
    if local.exists():
        return local
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass) / "ui" / "vendor" / "katex"
    return local


def _asset(name: str) -> str:
    try:
        return base64.b64encode((_katex_dir() / name).read_bytes()).decode("ascii")
    except OSError:
        return ""


def panel_html(items: list[tuple[str, str]], *, height: int = 190) -> str:
    """items 为 (样式类, 文本)；文本里的 $...$ 由 KaTeX 排版。"""
    js = _asset("katex.min.js")
    css = _asset("katex.embedded.css")
    texts = [str(text) for _, text in items]
    classes = [str(cls) for cls, _ in items]

    css_tag = (
        f'<link rel="stylesheet" href="data:text/css;base64,{css}">' if css else ""
    )
    js_tag = (
        f'<script src="data:text/javascript;base64,{js}"></script>' if js else ""
    )
    rows = "".join(
        f'<div class="dv-row {cls}" data-kx="{i}"></div>' for i, cls in enumerate(classes)
    )
    inner = f"""<!doctype html><html><head><meta charset="utf-8">{css_tag}
<style>
html,body{{margin:0;padding:2px 2px 6px;font:13px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif;color:#243044;background:transparent}}
.dv-row{{padding:1px 0;white-space:pre-wrap;overflow-wrap:anywhere}}
.dv-cap{{font-weight:600;color:#1b283c;padding-bottom:5px;margin-bottom:3px;border-bottom:1px solid #e4e9f0}}
.dv-legend{{color:#3c4a5e}}
.dv-note{{color:#6b7788;font-size:12px}}
.katex{{font-size:1.02em}}
</style></head><body>{rows}
{js_tag}
<script>
var T={json.dumps(texts, ensure_ascii=False)};
var S=document.querySelectorAll('[data-kx]');
function renderMixed(el, text){{
  el.textContent='';
  var re=/\\$([^$]+)\\$/g, last=0, m, frag=document.createDocumentFragment();
  while((m=re.exec(text))){{
    if(m.index>last) frag.appendChild(document.createTextNode(text.slice(last,m.index)));
    var span=document.createElement('span');
    frag.appendChild(span);
    try{{ if(window.katex){{ katex.render(m[1],span,{{throwOnError:false,displayMode:false}}); }}
          else{{ span.textContent=m[1]; }} }}
    catch(e){{ span.textContent=m[1]; }}
    last=m.index+m[0].length;
  }}
  if(last<text.length) frag.appendChild(document.createTextNode(text.slice(last)));
  if(!frag.childNodes.length) frag.appendChild(document.createTextNode(text));
  el.appendChild(frag);
}}
for(var i=0;i<S.length;i++){{ renderMixed(S[i],T[i]); }}
</script></body></html>"""
    esc = html.escape(inner, quote=True)
    return (
        f'<iframe srcdoc="{esc}" '
        f'style="width:100%;height:{int(height)}px;border:0;display:block;background:transparent" '
        f'title="交互图标注"></iframe>'
    )


def error_html(message: str) -> str:
    rows = [("dv-cap", "重绘失败"), ("dv-note", str(message))]
    return panel_html(rows, height=110)
