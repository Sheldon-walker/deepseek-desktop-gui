"""对话区前端：内嵌的 HTML/CSS/JS 字符串。

不依赖任何 CDN / 外部资源，离线可用。包含：
- 虚拟滚动懒加载（绝对定位 + ResizeObserver，恒定 DOM 节点数）
- 轻量 Markdown 渲染（表格 / 代码高亮 / 引用 / 列表 / 折叠思考）
- 与 Python 后端双向通信（window.chrome.webview.postMessage）
"""

from __future__ import annotations

from .assets import data_uri as _data_uri

CHAT_HTML = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{
  --bg:#ffffff; --surface:#ffffff; --surface-soft:#fafbfc; --card:#f6f7f9;
  --border:#e4e6ea; --border-soft:#eff0f3;
  --text:#1a1c1f; --text-soft:#5a6068; --text-dim:#9aa0aa;
  --accent:#4d6bfe; --accent-hover:#3b57e2; --accent-soft:#edf0ff;
  --user-bubble:#eef2ff; --user-bubble-border:#dee4ff;
  --code-bg:#f4f5f7; --code-border:#e6e8ec; --code-fg:#2b2f36;
  --code-inline:#b4442e; --warn-bg:#fff8e6; --warn-fg:#8a5a00;
  --thinking-bg:#fafafb; --thinking-text:#8b9199; --danger:#e5484d;
  --shadow:0 1px 3px rgba(0,0,0,0.06);
  /* 对话排版：由设置页「阅读排版」动态覆盖；默认值即「舒适阅读」预设 */
  --chat-pad-x:36px; --chat-lh:1.85; --chat-fs:16px;
  --chat-font:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI","PingFang SC",Arial,sans-serif;
  --chat-para:.55em;
}
body.dark{
  --bg:#16181b; --surface:#1c1e22; --surface-soft:#202227; --card:#26282d;
  --border:#34373d; --border-soft:#2a2d32;
  --text:#e7e9ec; --text-soft:#a9afb8; --text-dim:#7c848e;
  --accent:#7c93ff; --accent-hover:#94a7ff; --accent-soft:#262c45;
  --user-bubble:#262c45; --user-bubble-border:#39446a;
  --code-bg:#23252a; --code-border:#34373d; --code-fg:#d7dbe0;
  --code-inline:#ff9d7a; --warn-bg:#33291a; --warn-fg:#e0a65c;
  --thinking-bg:#1e2024; --thinking-text:#9aa0aa; --danger:#f0716e;
  --shadow:0 1px 3px rgba(0,0,0,0.4);
}
*{box-sizing:border-box}
html,body{margin:0;padding:0;height:100%;overflow:hidden;background:var(--bg)}
body{font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI","PingFang SC",Arial,sans-serif;font-size:15px;color:var(--text);line-height:1.7}
/* 排版只作用于对话消息区，侧栏 / 顶栏 / 输入栏等 UI 保持原有尺寸不被放大 */
#viewport{height:100%;overflow-y:auto;overflow-x:hidden;position:relative;scrollbar-width:thin;scrollbar-color:var(--border) transparent;
  font-family:var(--chat-font);font-size:var(--chat-fs);line-height:var(--chat-lh)}
#viewport::-webkit-scrollbar{width:9px}
#viewport::-webkit-scrollbar-thumb{background:var(--border);border-radius:5px}
#viewport::-webkit-scrollbar-thumb:hover{background:var(--text-dim)}
/* 长回答/长思考时的一键到底：浮在右下角，离底部远了才出现 */
.to-bottom{position:sticky;bottom:14px;left:100%;margin-left:-46px;margin-bottom:-40px;
  width:36px;height:36px;border-radius:50%;border:1px solid var(--border);
  background:var(--surface);color:var(--text-soft);cursor:pointer;z-index:5;
  box-shadow:0 2px 10px rgba(0,0,0,.14);display:none;align-items:center;justify-content:center;
  font-size:17px;line-height:1;padding:0;transition:opacity .15s ease}
.to-bottom:hover{background:var(--accent-soft);color:var(--accent);border-color:var(--accent)}
.to-bottom.on{display:flex}
#spacer{width:100%}
.msg{padding:10px var(--chat-pad-x)}

/* 用户消息 */
.user-row{display:flex;flex-direction:column;align-items:flex-end;gap:6px}
.user-bubble{max-width:78%;background:var(--user-bubble);border:1px solid var(--user-bubble-border);border-radius:14px;padding:10px 14px;white-space:pre-wrap;word-break:break-word}
.user-actions{display:flex;flex-direction:row;gap:6px;opacity:0;transition:opacity .15s}
.user-row:hover .user-actions{opacity:1}
.mini-btn{background:var(--bg);border:1px solid var(--border);color:var(--text-soft);font-size:12.5px;border-radius:10px;padding:4px 12px;cursor:pointer;line-height:1.5;transition:background .15s,border-color .15s,color .15s}
.mini-btn:hover{background:var(--surface-soft);border-color:var(--accent-soft);color:var(--accent)}
.user-files{margin-top:6px;font-size:12px;color:var(--text-soft)}
.user-files .f{display:flex;align-items:center;gap:6px;margin:3px 0}
.file-thumb{width:26px;height:26px;object-fit:cover;border-radius:5px;border:1px solid var(--border);flex-shrink:0}
.file-tag{font-size:10px;color:var(--accent);background:var(--accent-soft);border-radius:4px;padding:1px 5px}
.user-quotes{margin:0 0 8px;padding:6px 10px;border-left:3px solid var(--accent);border-radius:6px;background:rgba(127,127,127,.10);font-size:12px;color:var(--text-soft);max-height:132px;overflow:auto}
.user-quotes .uq-item{margin:2px 0;white-space:pre-wrap;word-break:break-word;line-height:1.55}
.user-quotes .uq-item::before{content:'❝ ';color:var(--accent);font-weight:700}
.user-quotes .uq-role{color:var(--text-dim);font-size:11px;margin-right:4px}

/* 助手消息 */
.asst-head{display:flex;align-items:center;gap:8px;margin-bottom:4px;min-width:0}
.asst-avatar{width:30px;height:30px;object-fit:contain;flex-shrink:0;display:block}
body.dark .asst-avatar{background:rgba(255,255,255,.9);border-radius:50%;padding:2px;box-sizing:border-box}
.asst-meta{font-size:12px;color:var(--text-dim);min-width:0;overflow-wrap:anywhere;line-height:1.5}
.asst-actions{display:flex;gap:4px;margin-top:8px;opacity:0;transition:opacity .15s}
.msg:hover .asst-actions{opacity:1}
.ghost-btn{background:var(--bg);border:1px solid var(--border);color:var(--text-soft);font-size:12.5px;border-radius:10px;padding:4px 12px;cursor:pointer;line-height:1.5;transition:background .15s,border-color .15s,color .15s}
.ghost-btn:hover{background:var(--surface-soft);border-color:var(--accent-soft);color:var(--accent)}
.ghost-btn.active{color:var(--accent);border-color:var(--accent-soft);background:var(--accent-soft)}

/* 选中消息文本时浮出的工具条（朗读 / 引用） */
.sel-bar{position:fixed;z-index:60;display:flex;gap:2px;padding:4px;border-radius:12px;background:var(--surface);border:1px solid var(--border);box-shadow:0 6px 22px rgba(0,0,0,.16)}
.sel-bar button{display:inline-flex;align-items:center;gap:5px;height:30px;padding:0 11px;border:none;border-radius:8px;background:transparent;color:var(--text-soft);font-size:12.5px;cursor:pointer;white-space:nowrap}
.sel-bar button:hover{background:var(--accent-soft);color:var(--accent)}

/* 正文 */
.asst-body{word-break:break-word}
.asst-body.streaming{white-space:pre-wrap}
.asst-body h1{font-size:1.35em;margin:var(--chat-para) 0 .3em}
.asst-body h2{font-size:1.2em;margin:var(--chat-para) 0 .28em}
.asst-body h3{font-size:1.08em;margin:var(--chat-para) 0 .25em}
.asst-body p{margin:var(--chat-para) 0}
.asst-body ul,.asst-body ol{margin:var(--chat-para) 0;padding-left:1.6em}
.asst-body li{margin:calc(var(--chat-para) * .35) 0}
.asst-body blockquote{margin:.5em 0;padding:4px 14px;border-left:3px solid var(--border);color:var(--text-soft)}
.asst-body hr{border:none;border-top:1px solid var(--border);margin:.8em 0}
.asst-body a{color:var(--accent);text-decoration:none;cursor:pointer}
.asst-body a:hover{text-decoration:underline}
.asst-body code.inline{background:var(--code-bg);border:1px solid var(--code-border);color:var(--code-inline);border-radius:4px;padding:1px 5px;font-family:"Cascadia Mono",Consolas,"Courier New",monospace;font-size:.88em}
.asst-body pre{background:var(--code-bg);border:1px solid var(--code-border);border-radius:10px;padding:12px 14px;overflow-x:auto;margin:.5em 0}
.asst-body pre code{font-family:"Cascadia Mono",Consolas,"Courier New",monospace;font-size:.86em;line-height:1.55;color:var(--code-fg);white-space:pre}
.code-head{display:flex;justify-content:space-between;align-items:center;background:var(--code-bg);border:1px solid var(--code-border);border-bottom:none;border-radius:10px 10px 0 0;padding:6px 12px;font-size:12px;color:var(--text-dim)}
.code-head + pre{border-radius:0 0 10px 10px;margin-top:0}
.copy-code{background:transparent;border:none;color:var(--text-dim);font-size:12px;cursor:pointer}
.copy-code:hover{color:var(--text-soft)}
/* 语法高亮 */
.tok-kw{color:#7c3aed}.tok-str{color:#16a34a}.tok-num{color:#d97706}.tok-com{color:#9aa0aa;font-style:italic}.tok-fn{color:#2563eb}
body.dark .tok-kw{color:#c4a5ff}.tok-kw,body.dark .tok-kw{color:#a78bfa}.tok-str,body.dark .tok-str{color:#6ee7a0}.tok-num,body.dark .tok-num{color:#fbbf63}.tok-com,body.dark .tok-com{color:#7c848e}.tok-fn,body.dark .tok-fn{color:#7cb8ff}

/* Mermaid 图表卡片：与代码块/表格同一套变量，跟随阅读排版与深浅色 */
.mm-wrap{margin:.6em 0;border:1px solid var(--code-border);border-radius:10px;background:var(--code-bg);overflow:hidden}
.mm-head{display:flex;align-items:center;gap:6px;flex-wrap:wrap;padding:6px 10px;background:var(--surface-soft);border-bottom:1px solid var(--border-soft)}
.mm-tag{font-size:11.5px;font-weight:600;color:var(--text-dim);letter-spacing:.3px;margin-right:2px}
.mm-tabbar{display:inline-flex;border:1px solid var(--border);border-radius:8px;overflow:hidden;background:var(--surface)}
.mm-tab{background:transparent;border:none;color:var(--text-soft);font-size:12px;padding:3px 11px;cursor:pointer;line-height:1.6}
.mm-tab + .mm-tab{border-left:1px solid var(--border-soft)}
.mm-tab.on{background:var(--accent-soft);color:var(--accent);font-weight:600}
.mm-tools{display:flex;gap:4px;margin-left:auto;flex-wrap:wrap}
.mm-tool{background:var(--surface);border:1px solid var(--border);color:var(--text-soft);font-size:12px;border-radius:7px;padding:3px 9px;cursor:pointer;line-height:1.6;white-space:nowrap}
.mm-tool:hover{background:var(--accent-soft);border-color:var(--accent);color:var(--accent)}
.mm-stage{position:relative;overflow:hidden;background:var(--surface);min-height:80px;touch-action:pan-y;cursor:grab}
.mm-stage.grabbing{cursor:grabbing}
.mm-stage svg{display:block;margin:0;max-width:none}
.mm-canvas{transform-origin:0 0;will-change:transform}
/* 全屏浮层用的是 .mm-full-stage，不是 .mm-stage；漏掉这条会让缩放按"中心"算，
   图片整体被推向左上、底部被裁掉 */
.mm-code{display:none;margin:0;padding:12px 14px;background:var(--code-bg);border-top:1px solid var(--border-soft);font-family:"Cascadia Mono",Consolas,"Courier New",monospace;font-size:.86em;line-height:1.55;color:var(--code-fg);white-space:pre;overflow:auto;max-height:360px}
.mm-wrap.show-code .mm-stage{display:none}
.mm-wrap.show-code .mm-code{display:block}
.mm-tools .mm-tool[disabled]{opacity:.4;cursor:default}
.mm-error{margin:0;padding:10px 14px;font-size:12.5px;color:var(--warn-fg);background:var(--warn-bg);white-space:pre-wrap;word-break:break-word}
.mm-fallback-note{font-size:11.5px;color:var(--text-dim);padding:2px 12px 8px}
.mm-full{position:fixed;inset:0;z-index:200;background:rgba(0,0,0,.78);display:flex;flex-direction:column}
.mm-full-bar{height:50px;flex-shrink:0;display:flex;align-items:center;gap:8px;padding:0 16px;background:var(--surface);border-bottom:1px solid var(--border);color:var(--text-soft);font-size:13px}
.mm-full-bar .mm-tools{margin-left:0}
.mm-full-stage{flex:1;overflow:hidden;position:relative;cursor:grab;background:var(--surface);touch-action:none}
.mm-full-stage.grabbing{cursor:grabbing}
.mm-full-stage svg{display:block;transform-origin:0 0}
.mm-full-hint{position:absolute;left:16px;bottom:12px;font-size:12px;color:var(--text-dim);background:var(--surface);border:1px solid var(--border);border-radius:8px;padding:4px 10px}
body.dark .mm-full{background:rgba(0,0,0,.88)}

/* Python 绘图卡片：像课本插图那样嵌在正文里——无边框、无标题条，
   工具条悬停才出现；图注由后端画在 SVG 底部，导出时一起带走 */
.plot-list{margin:.9em 0}
.plot-wrap{position:relative;border:none;background:transparent;overflow:visible;border-radius:0}
.plot-wrap .mm-head{position:absolute;top:-4px;right:0;z-index:3;pointer-events:none;
  padding:2px 4px;background:transparent;
  border:none;opacity:0;transition:opacity .16s ease}
.plot-wrap:hover .mm-head,.plot-wrap:focus-within .mm-head{opacity:1;pointer-events:auto;
  background:var(--surface-soft);border:1px solid var(--border-soft);border-radius:7px}
.plot-wrap .mm-tag{display:none}
.plot-wrap .mm-stage{min-height:120px;background:transparent}
.plot-wrap .mm-stage svg{max-width:none;margin:0}

/* Viser 交互视图卡片：工具条常驻（「改代码」是主要入口，不能藏到悬停里） */
.viser-list{margin:.9em 0}
.viser-wrap{position:relative;border:1px solid var(--border-soft);border-radius:10px;
  overflow:hidden;background:var(--surface-soft);margin:.65em 0}
.viser-wrap .mm-head{position:absolute;top:8px;right:8px;z-index:3;display:flex;gap:5px;
  opacity:.94;pointer-events:auto;transition:opacity .16s ease}
.viser-wrap:hover .mm-head,.viser-wrap:focus-within .mm-head{opacity:1}
.viser-wrap .mm-tag{display:none}
.viser-stage{width:100%;height:430px;background:#fff;position:relative;
  display:flex;align-items:center;justify-content:center;color:#8a94a3;font-size:13px}
.viser-stage iframe{position:absolute;inset:0;width:100%;height:100%;border:0;display:block;background:#fff}
.viser-cap{padding:7px 12px 9px;font-size:12.5px;line-height:1.6;color:var(--text-soft);
  border-top:1px solid var(--border-soft);background:var(--card)}

/* KaTeX 数学公式：字体已内嵌，配色跟随正文 currentColor */
.math-block{margin:.55em 0;padding:2px 0;overflow-x:auto;overflow-y:hidden;text-align:center;max-width:100%}
.math-block:not(.kx-done){font-family:"Cascadia Mono",Consolas,monospace;font-size:.86em;line-height:1.6;text-align:left;white-space:pre-wrap;word-break:break-word;color:var(--text-soft);background:var(--code-bg);border:1px solid var(--code-border);border-radius:8px;padding:8px 12px}
.kx-inline{display:inline-block;vertical-align:baseline;max-width:100%}
.katex{font-size:1.05em}
.katex-display{margin:.3em 0}
.katex-display>.katex{white-space:normal}
/* 公式过长时横向滚动而不是撑破气泡 */
.katex-display{overflow-x:auto;overflow-y:hidden;padding-bottom:2px}

/* 表格 */
.asst-body table{border-collapse:collapse;margin:.6em 0;font-size:.92em;display:block;overflow-x:auto}
.asst-body th,.asst-body td{border:1px solid var(--border);padding:6px 12px;text-align:left}
.asst-body th{background:var(--surface-soft);font-weight:600}
.asst-body tr:nth-child(even) td{background:var(--surface-soft)}

/* 正文里的来源索引（上标） */
sup.ref{display:inline;font-size:10px;font-weight:600;line-height:1;color:var(--accent);background:var(--accent-soft);border-radius:4px;padding:1px 3px;margin:0 1px;position:relative;top:-2px;cursor:pointer;transition:background .15s,color .15s}
sup.ref:hover{background:var(--accent);color:#fff}
sup.ref.plain{cursor:default;color:var(--text-dim);background:var(--surface-soft)}

/* 思考过程 */
.reason-wrap{margin:4px 0 8px}
.reason-toggle{background:transparent;border:none;color:var(--thinking-text);font-size:12.5px;cursor:pointer;padding:2px 0;display:flex;align-items:center;gap:4px}
.reason-toggle:hover{color:var(--text-soft)}
.reason-toggle .arrow{transition:transform .15s;display:inline-block}
.reason-box{background:var(--thinking-bg);border:1px solid var(--border-soft);border-radius:10px;padding:10px 14px;margin-top:4px;color:var(--thinking-text);font-size:13px;white-space:pre-wrap;word-break:break-word}
.reason-box.hidden{display:none}

/* 联网记录：一行小胶囊，点开在右侧看来源（长查询不再折成好几行） */
.notes{margin:8px 0 2px}
.note-chip{display:inline-flex;align-items:center;gap:7px;max-width:100%;background:var(--surface-soft);border:1px solid var(--border-soft);border-radius:999px;padding:4px 11px;font-size:12.5px;color:var(--text-soft);cursor:pointer;transition:background .15s,border-color .15s,color .15s}
.note-chip:hover{background:var(--accent-soft);border-color:var(--accent);color:var(--accent)}
.note-chip .ic{display:flex;align-items:center;color:var(--accent);flex-shrink:0}
.note-chip .txt{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.note-chip .go{color:var(--text-dim);font-size:11px;flex-shrink:0}
.note-chip:hover .go{color:var(--accent)}

/* 费用徽标 */
.footer-bar{display:flex;justify-content:space-between;align-items:center;gap:10px;background:var(--accent-soft);border-radius:8px;padding:6px 12px;margin-top:8px;font-size:12px}
.footer-detail{color:var(--text-soft)}
.footer-cost{color:var(--accent);font-weight:700;white-space:nowrap}

/* 错误 */
.asst-body.error{color:var(--danger)}

/* 提示条 */
.notice{text-align:center;font-size:12.5px;color:var(--text-dim);padding:4px 0}
.notice.expand-btn{color:var(--accent);cursor:pointer;background:var(--surface-soft);border:1px solid var(--border);border-radius:8px;padding:6px 14px;display:inline-block}
.notice.expand-btn:hover{background:var(--card)}

/* 欢迎页 */
.welcome{display:flex;flex-direction:column;align-items:flex-start;justify-content:center;min-height:60vh;padding:20px var(--chat-pad-x)}
.welcome h1{font-size:28px;margin:0 0 8px}
.welcome p{color:var(--text-dim);margin:0}

/* 交互图本地代码编辑器 */
.ds-modal{position:fixed;inset:0;background:rgba(15,20,30,.48);display:none;align-items:center;justify-content:center;z-index:9999;padding:20px}
.ds-modal.on{display:flex}
.ds-dialog{width:min(760px,94vw);max-height:88vh;background:var(--card);border:1px solid var(--border);border-radius:14px;box-shadow:0 18px 60px rgba(0,0,0,.24);display:flex;flex-direction:column;overflow:hidden}
.ds-dialog h3{margin:0;padding:11px 12px 11px 18px;font-size:15px;border-bottom:1px solid var(--border-soft);display:flex;align-items:center;justify-content:space-between;gap:10px}
.ds-close{border:none;background:transparent;color:var(--text-dim);font-size:21px;line-height:1;width:28px;height:28px;border-radius:6px;cursor:pointer;flex-shrink:0}
.ds-close:hover{background:var(--surface-soft);color:var(--text)}
.ds-body{padding:14px 18px;overflow:auto}
.ds-field{display:flex;flex-direction:column;gap:5px;margin-bottom:12px}
.ds-field label{font-size:12px;color:var(--text-dim)}
.ds-input,.ds-textarea{width:100%;box-sizing:border-box;background:var(--surface-soft);color:var(--text);border:1px solid var(--border);border-radius:8px;padding:8px 10px;font:13px/1.5 inherit;outline:none}
.ds-input:focus,.ds-textarea:focus{border-color:var(--accent)}
.ds-textarea{resize:vertical;min-height:74px}
.ds-code{min-height:180px;font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:12.5px;white-space:pre;tab-size:4}
.ds-actions{display:flex;justify-content:flex-end;gap:8px;padding:10px 18px;border-top:1px solid var(--border-soft)}
.ds-btn{border:1px solid var(--border);background:var(--surface-soft);color:var(--text);border-radius:8px;padding:7px 15px;font-size:12.5px;cursor:pointer}
.ds-btn:hover{border-color:var(--accent);color:var(--accent)}
.ds-btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}
/* 「助手」：可多轮对话、能发图指出要改的部位；代码由用户点「应用」才填入，不自动改 */
.ds-ai{border-top:1px solid var(--border-soft);margin-top:14px;padding-top:10px}
.ai-head{display:flex;align-items:center;gap:10px;font-size:12.5px;font-weight:600;margin-bottom:7px;min-height:26px}
.ai-log{max-height:132px;overflow:auto;border:1px solid var(--border-soft);border-radius:8px;background:var(--surface-soft);padding:9px;margin-bottom:8px}
.ai-msg{margin:0 0 9px;font-size:12.5px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.ai-msg:last-child{margin-bottom:0}
.ai-msg .who{display:block;font-size:11px;color:var(--text-dim);margin-bottom:3px}
.ai-msg.user{background:var(--accent-soft);border-radius:8px;padding:7px 9px}
.ai-msg.err{color:var(--danger)}
.ai-msg img{max-width:100%;max-height:100px;border-radius:6px;display:block;margin:5px 0}
.ai-apply{border:1px solid var(--accent);background:transparent;color:var(--accent);border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;margin-top:6px}
.ai-apply:hover{background:var(--accent-soft)}
.ai-thumbs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:7px}
.ai-thumbs:empty{display:none}
.ai-thumb{position:relative;width:52px;height:52px;border-radius:6px;overflow:hidden;border:1px solid var(--border)}
.ai-thumb img{width:100%;height:100%;object-fit:cover}
.ai-thumb button{position:absolute;top:0;right:0;border:none;background:rgba(0,0,0,.55);color:#fff;width:16px;height:16px;line-height:14px;font-size:12px;cursor:pointer;padding:0}
.ai-compose{display:flex;gap:7px;align-items:flex-end}
.ai-compose textarea{flex:1;min-height:44px;max-height:110px;resize:vertical;margin:0}
.ai-send{border:1px solid var(--border);background:var(--surface-soft);color:var(--text);border-radius:8px;padding:0 12px;height:36px;font-size:12.5px;cursor:pointer;white-space:nowrap}
.ai-send{background:var(--accent);border-color:var(--accent);color:#fff}
.ai-status{font-size:12px;color:var(--text-dim);margin-top:6px;min-height:16px}
.ai-head .ai-actions{margin-left:auto;display:flex;gap:6px;font-weight:400}
.ai-head .ai-actions:empty{display:none}
</style>
</head>
<body>
<div id="viewport"><div id="spacer"></div><button type="button" class="to-bottom" title="滚到底部" aria-label="滚到底部">↓</button></div>
<script>
"use strict";
var viewport = document.getElementById('viewport');
var spacer = document.getElementById('spacer');

// ---------------- 状态 ----------------
var items = [];          // {id, kind:'user'|'assistant'|'notice', data, el}
var stickBottom = true;

// ---------------- 通信 ----------------
function post(obj){
  try{ window.chrome.webview.postMessage(obj); }catch(e){}
}

window.chrome.webview.addEventListener('message', function(e){
  var msg;
  try{ msg = typeof e.data === 'string' ? JSON.parse(e.data) : e.data; }catch(err){ return; }
  handle(msg);
});

function handle(msg){
  try{
    switch(msg.type){
      case 'clear': clearAll(); break;
      case 'welcome': showWelcome(); break;
      case 'history': renderHistory(msg.data); break;
      case 'user': addUser(msg.data); break;
      case 'assistant_begin': beginAssistant(msg.data); break;
      case 'reasoning': appendReasoning(msg.data); break;
      case 'content': appendContent(msg.data); break;
      case 'note': appendNote(msg.data); break;
      case 'assistant_end': endAssistant(msg.data); break;
      case 'speak_state': setSpeakState(msg.data); break;
      case 'error': markError(msg.data); break;
      case 'scroll_end': scrollToEnd(); break;
      case 'theme': setTheme(!!(msg.data && msg.data.dark)); break;
      case 'mermaid_config': setMermaidEnabled(msg.data); break;
      case 'katex_chunk': katexChunk(msg.data); break;
      case 'code_editor': openCodeEditor(msg.data); break;
      case 'ai_chat_status': setAiChatStatus(msg.data); break;
      case 'ai_chat_result': applyAiChatResult(msg.data); break;
      case 'notice': addNotice(msg.data); break;
      default: break;
    }
  }catch(err){
    // 单条消息渲染失败不能吞掉：至少留痕，否则整条助手回复凭空消失
    if(window.console && console.error) console.error('[chat] 渲染消息失败：' + msg.type, err);
  }
}

// ---------------- 懒加载渲染（正常文档流 + 按需 prepend） ----------------
var renderStart = 0;   // 已渲染到的最早消息索引
var BATCH = 40;        // 每次向上加载的消息条数

function buildMsgEl(it){
  var el = document.createElement('div');
  el.className = 'msg';
  if(it.kind==='user' || it.kind==='assistant'){
    var d = it.data || {};
    if(d.index !== undefined && d.index !== null) el.setAttribute('data-index', d.index);
    el.setAttribute('data-role', it.kind);
  }
  if(it.kind==='user') el.appendChild(buildUser(it));
  else if(it.kind==='assistant') el.appendChild(buildAssistant(it));
  else el.appendChild(buildNotice(it.data));
  return el;
}

function clearAll(){
  items = [];
  spacer.innerHTML = '';
  renderStart = 0;
}

// 初始渲染：只渲染最近 BATCH 条（旧消息留待向上滚动时懒加载）
function initialRender(){
  var n = items.length;
  renderStart = Math.max(0, n - BATCH);
  for(var i=renderStart; i<n; i++){
    var el = buildMsgEl(items[i]);
    items[i].el = el;
    spacer.appendChild(el);
  }
  updateToBottom();
}

// 向上滚动接近顶部时，prepend 更早的 BATCH 条，并补偿 scrollTop 保持视口稳定
function loadMore(){
  if(renderStart <= 0) return;
  var oldH = viewport.scrollHeight;
  var oldTop = viewport.scrollTop;
  var newStart = Math.max(0, renderStart - BATCH);
  var frag = document.createDocumentFragment();
  for(var i=newStart; i<renderStart; i++){
    var el = buildMsgEl(items[i]);
    items[i].el = el;
    frag.appendChild(el);
  }
  spacer.insertBefore(frag, spacer.firstChild);
  renderStart = newStart;
  viewport.scrollTop = oldTop + (viewport.scrollHeight - oldH);
}

// 追加一条新消息（流式/发送时用）
function addItem(it){
  items.push(it);
  var el = buildMsgEl(it);
  it.el = el;
  spacer.appendChild(el);
  if(stickBottom) scrollToEnd();
  updateToBottom();
}

// ---------------- 滚动 ----------------
var toBottomBtn = null;
function updateToBottom(){
  if(!toBottomBtn) toBottomBtn = document.querySelector('.to-bottom');
  if(!toBottomBtn) return;
  var far = (viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight) > 240;
  toBottomBtn.classList.toggle('on', far);
}
viewport.addEventListener('scroll', function(){
  stickBottom = (viewport.scrollHeight - viewport.scrollTop - viewport.clientHeight) < 80;
  updateToBottom();
  if(viewport.scrollTop < 1200){ loadMore(); }
});
function scrollToEnd(){
  stickBottom = true;
  requestAnimationFrame(function(){
    viewport.scrollTop = viewport.scrollHeight;
    updateToBottom();
  });
}
document.addEventListener('click', function(e){
  var b = e.target && e.target.closest ? e.target.closest('.to-bottom') : null;
  if(b) scrollToEnd();
});

// ---------------- 消息构建 ----------------
var AVATAR_SRC = '__AVATAR__';

function buildUser(it){
  var d = it.data || {};
  var row = document.createElement('div');
  row.className = 'user-row';

  var actions = document.createElement('div');
  actions.className = 'user-actions';
  if(d.index!==undefined && d.index!==null){
    var editBtn = document.createElement('button');
    editBtn.className='mini-btn'; editBtn.textContent='编辑';
    editBtn.onclick=function(){ post({type:'edit_user', data:{index:d.index, text:d.text||''}}); };
    actions.appendChild(editBtn);
  }
  var copyBtn = document.createElement('button');
  copyBtn.className='mini-btn'; copyBtn.textContent='复制';
  copyBtn.onclick=function(){ post({type:'copy_user', data:d.text||''}); };
  actions.appendChild(copyBtn);
  if(d.index!==undefined && d.index!==null){
    var delBtn = document.createElement('button');
    delBtn.className='mini-btn'; delBtn.textContent='删除';
    delBtn.onclick=function(){ post({type:'delete_msg', data:{index:d.index}}); };
    actions.appendChild(delBtn);
  }
  var bubble = document.createElement('div');
  bubble.className='user-bubble';
  bubble.textContent = d.text || '';
  if(d.quotes && d.quotes.length){
    var qbox = document.createElement('div'); qbox.className='user-quotes';
    d.quotes.forEach(function(q){
      var t = (q && typeof q === 'object') ? (q.text || '') : String(q || '');
      if(!t) return;
      var item = document.createElement('div'); item.className='uq-item';
      if(q && q.role){ var r=document.createElement('span'); r.className='uq-role'; r.textContent=q.role+'：'; item.appendChild(r); }
      item.appendChild(document.createTextNode(t.slice(0, 600)));
      qbox.appendChild(item);
    });
    if(qbox.childNodes.length) bubble.insertBefore(qbox, bubble.firstChild);
  }
  if(d.files && d.files.length){
    var fs = document.createElement('div'); fs.className='user-files';
    d.files.forEach(function(f){
      var s = document.createElement('span'); s.className='f';
      if(f.thumb){
        var im = document.createElement('img'); im.className='file-thumb'; im.src=f.thumb; im.alt='';
        s.appendChild(im);
      }else{
        s.appendChild(document.createTextNode('📎 '));
      }
      s.appendChild(document.createTextNode(f.name||f.file_id||'图片'));
      if(f.kind==='modlens'){ var tg=document.createElement('span'); tg.className='file-tag'; tg.textContent='ModLens'; s.appendChild(tg); }
      else if(f.kind==='vision'){ var tg2=document.createElement('span'); tg2.className='file-tag'; tg2.textContent='视觉'; s.appendChild(tg2); }
      fs.appendChild(s);
    });
    bubble.appendChild(fs);
  }
  bindMath(bubble);
  row.appendChild(bubble);
  row.appendChild(actions);
  return row;
}

function buildAssistant(it){
  var d = it.data || {};
  var wrap = document.createElement('div');

  var head = document.createElement('div'); head.className='asst-head';
  var av = document.createElement('img'); av.className='asst-avatar'; av.src=AVATAR_SRC; av.alt='';
  var meta = document.createElement('span'); meta.className='asst-meta'; meta.textContent=(d.model||'')+(d.time?(' · '+d.time):'');

  head.appendChild(av); head.appendChild(meta);
  wrap.appendChild(head);

  // 思考过程
  if(d.reasoning){
    var reasonWrap = document.createElement('div'); reasonWrap.className='reason-wrap';
    var toggle = document.createElement('button'); toggle.className='reason-toggle';
    var arrow = document.createElement('span'); arrow.className='arrow'; arrow.textContent='▸';
    var tlabel = document.createElement('span'); tlabel.textContent=' 思考过程 · '+d.reasoning.length+' 字';
    toggle.appendChild(arrow); toggle.appendChild(tlabel);
    var box = document.createElement('div'); box.className='reason-box hidden'; box.textContent=d.reasoning;
    toggle.onclick=function(){
      if(box.classList.contains('hidden')){ box.classList.remove('hidden'); arrow.textContent='▾'; }
      else{ box.classList.add('hidden'); arrow.textContent='▸'; }
    };
    reasonWrap.appendChild(toggle); reasonWrap.appendChild(box);
    wrap.appendChild(reasonWrap);
    it._reasonBox = box;
  }

  // 正文
  var body = document.createElement('div'); body.className='asst-body';
  if(d.streaming){
    body.classList.add('streaming');
    body.textContent = d.content || '';
  }else if(d.error){
    body.classList.add('error');
    body.textContent = d.content || '';
  }else{
    var injected = injectRefs(d.content || '', d.citations);
    // 没有配图时别把 {{plot:1}} / {{viser:1}} 原样留在正文里（工具失败/旧消息）
    var text = (d.plots && d.plots.length) ? injected.text : stripPlotTokens(injected.text);
    text = (d.visers && d.visers.length) ? text : stripViserTokens(text);
    body.innerHTML = markdown(text, !injected.indexed);
    bindLinks(body);
    bindCodeCopy(body);
    bindRefs(body, d);
    bindMermaid(body);
    bindMath(body);
    bindPlots(body, d.plots);
    bindVisers(body, d.visers, d.index);
  }
  wrap.appendChild(body);
  it._bodyEl = body;

  // 联网记录 / 来源 / 引用：正文里只留一个入口胶囊，明细全在右侧栏
  //（以前这里会把 30 多条搜索结果平铺在消息下面，又长又重复）
  var srcBox = document.createElement('div'); srcBox.className='notes';
  var chip = buildSourceChip(d);
  if(chip){ srcBox.appendChild(chip); wrap.appendChild(srcBox); it._notesEl = srcBox; }

  // 费用徽标
  if(d.footer || d.cost){
    var bar = document.createElement('div'); bar.className='footer-bar';
    var det = document.createElement('span'); det.className='footer-detail'; det.textContent=d.footer||'';
    var cost = document.createElement('span'); cost.className='footer-cost'; cost.textContent=d.cost||'';
    bar.appendChild(det); bar.appendChild(cost);
    wrap.appendChild(bar);
  }

  // 底部操作行：重新生成 / 朗读 / 复制 / 删除
  var actions = document.createElement('div'); actions.className='asst-actions';
  if(d.regen){
    var regenBtn = document.createElement('button'); regenBtn.className='ghost-btn'; regenBtn.textContent='重新生成';
    regenBtn.onclick=function(){ post({type:'regen'}); };
    actions.appendChild(regenBtn);
  }
  var speakBtn = document.createElement('button'); speakBtn.className='ghost-btn'; speakBtn.textContent='朗读';
  speakBtn.onclick=function(){ post({type:'speak', data:{id:it.id, state: it._speakState||'idle'}}); };
  actions.appendChild(speakBtn);
  var copyBtn = document.createElement('button'); copyBtn.className='ghost-btn'; copyBtn.textContent='复制';
  copyBtn.onclick=function(){ post({type:'copy', data:d.content||''}); };
  actions.appendChild(copyBtn);
  if(d.index!==undefined && d.index!==null){
    var delBtn = document.createElement('button'); delBtn.className='ghost-btn'; delBtn.textContent='删除';
    delBtn.onclick=function(){ post({type:'delete_msg', data:{index:d.index}}); };
    actions.appendChild(delBtn);
  }
  wrap.appendChild(actions);
  it._speakBtn = speakBtn;

  return wrap;
}

var ICON_LINK = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M10 13a5 5 0 0 0 7 0l2-2a5 5 0 0 0-7-7l-1 1"></path><path d="M14 11a5 5 0 0 0-7 0l-2 2a5 5 0 0 0 7 7l1-1"></path></svg>';
var ICON_SEARCH = '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"><circle cx="11" cy="11" r="7"></circle><path d="M20.5 20.5l-3.8-3.8"></path></svg>';

// 把一堆原始联网记录（"联网搜索：xxx（3 条结果）"）压成一句话
function summarizeNotes(notes){
  var s=0, r=0, src=0, single='';
  for(var i=0;i<notes.length;i++){
    var n=String(notes[i]||'').trim();
    if(!n) continue;
    var m=n.match(/（(\d+)\s*条结果）/);
    if(n.indexOf('联网搜索')===0 || n.indexOf('图片搜索')===0){
      s++;
      if(m) src += parseInt(m[1],10);
      if(!single && n.indexOf('未命名')<0) single = n.replace(/（\d+\s*条结果）$/,'');
    } else if(n.indexOf('联网动作')!==0){
      r++;
    }
  }
  var label='';
  if(s===1 && r===0 && single){ label = single; }
  else {
    var bits=[];
    if(s) bits.push(s>1 ? ('联网搜索 '+s+' 次') : '联网搜索');
    if(r) bits.push('读取网页 '+r+' 个');
    label = bits.join(' · ');
  }
  if(src) label += ' · '+src+' 条来源';
  return label;
}

function renderNotes(it){
  if(!it.el) return;
  var chip = buildSourceChip(it.data);
  if(!chip) return;
  if(!it._notesEl){
    var wrap = it.el.firstChild; if(!wrap) return;
    var box = document.createElement('div'); box.className='notes';
    var actions = wrap.querySelector('.asst-actions');
    if(actions) wrap.insertBefore(box, actions); else wrap.appendChild(box);
    it._notesEl = box;
  }
  it._notesEl.innerHTML = '';
  it._notesEl.appendChild(chip);
}

function buildNotice(data){
  var d = data || {};
  var n = document.createElement('div'); n.className='notice';
  if(d.expand){
    var b = document.createElement('span'); b.className='expand-btn'; b.textContent=d.text||'展开更早的消息';
    b.onclick=function(){ post({type:'expand_history'}); };
    n.appendChild(b);
  }else{
    n.textContent = d.text || '';
  }
  return n;
}

function buildSourceChip(d){
  var notes = (d && d.notes) || [];
  var refCount = ((d && d.sources) ? d.sources.length : 0) + ((d && d.citations) ? d.citations.length : 0);
  var label = summarizeNotes(notes);
  var icon = ICON_SEARCH;
  if(!label){
    if(!refCount) return null;
    label = '参考来源 ' + refCount + ' 条';
    icon = ICON_LINK;
  }
  var chip = document.createElement('div');
  chip.className = 'note-chip';
  chip.title = notes.length ? notes.join('\n') : label;
  var ic = document.createElement('span'); ic.className='ic'; ic.innerHTML = icon;
  var tx = document.createElement('span'); tx.className='txt'; tx.textContent = label;
  var go = document.createElement('span'); go.className='go'; go.textContent = '查看来源 ›';
  chip.appendChild(ic); chip.appendChild(tx); chip.appendChild(go);
  chip.onclick = function(){
    post({type:'show_sources', data:{index:(d.index===undefined?null:d.index), note:(notes[0]||'')}});
  };
  return chip;
}

// ---------------- 交互图本地代码编辑器 ----------------
function modal(title, bodyHtml){
  var mask = document.createElement('div');
  mask.className = 'ds-modal on';
  var dlg = document.createElement('div');
  dlg.className = 'ds-dialog';
  dlg.innerHTML = '<h3><span class="ds-title"></span><button type="button" class="ds-close" aria-label="关闭" title="关闭">×</button></h3>'+
    '<div class="ds-body"></div><div class="ds-actions"></div>';
  dlg.querySelector('.ds-title').textContent = title;
  dlg.querySelector('.ds-body').innerHTML = bodyHtml;
  mask.appendChild(dlg);
  document.body.appendChild(mask);
  var close = function(){ mask.remove(); };
  dlg.querySelector('.ds-close').onclick = close;
  mask.addEventListener('mousedown', function(e){ if(e.target === mask) close(); });
  return {mask:mask, dlg:dlg, body:dlg.querySelector('.ds-body'), actions:dlg.querySelector('.ds-actions')};
}
function dsButton(text, primary, onClick){
  var b = document.createElement('button');
  b.type = 'button'; b.className = 'ds-btn' + (primary ? ' primary' : ''); b.textContent = text;
  b.onclick = onClick; return b;
}
// 「助手」对话：可以连续提问、发图指出要改的部位；助手给出代码后由用户点「应用」才填入，
// 不会一声令下就自动改代码。历史留在前端，每轮连同当前代码/图注一起交给应用里的 API。
var AI_HIST = [], AI_IMGS = [], AI_BUSY = false, AI_PENDING = null, AI_LAST_TEXT = '';
var AI_CTX = null;   // {url, index}：对话历史写到这条交互图上，随会话落盘
function aiSaveChat(){
  if(!AI_CTX) return;
  post({type:'ai_chat_save', data:{url:AI_CTX.url, index:AI_CTX.index,
    chat:AI_HIST.slice(-40).map(function(x){ return {role:x.role, text:String(x.text||'')}; })}});
}
function setAiChatStatus(d){
  var el = document.querySelector('.ai-status');
  if(el) el.textContent = String((d && d.text) || '');
}
function aiAddMsg(role, text, images, isErr){
  var box = document.querySelector('.ai-log'); if(!box) return null;
  var el = document.createElement('div');
  el.className = 'ai-msg ' + (role === 'user' ? 'user' : 'bot') + (isErr ? ' err' : '');
  if(role !== 'user'){
    var who = document.createElement('span'); who.className = 'who'; who.textContent = '助手';
    el.appendChild(who);
  }
  (images || []).forEach(function(uri){
    var im = document.createElement('img'); im.src = uri; im.alt = '附图'; el.appendChild(im);
  });
  var t = document.createElement('div'); t.textContent = String(text || ''); el.appendChild(t);
  box.appendChild(el); box.scrollTop = box.scrollHeight;
  // 助手回复和图注一样走 KaTeX：$...$ 先包占位，引擎就绪后原地排版
  if(typeof bindMath === 'function') bindMath(el);
  return el;
}
function aiSetBusy(on){
  AI_BUSY = !!on;
  var send = document.querySelector('.ai-send');
  if(send){ send.disabled = on; send.textContent = on ? '…' : '发送'; }
  setAiChatStatus({text: on ? '助手正在思考…' : ''});
}
function aiRenderThumbs(){
  var box = document.querySelector('.ai-thumbs'); if(!box) return;
  box.innerHTML = '';
  AI_IMGS.forEach(function(uri, i){
    var d = document.createElement('div'); d.className = 'ai-thumb';
    var im = document.createElement('img'); im.src = uri; im.alt = '待发图片';
    var x = document.createElement('button'); x.type = 'button'; x.textContent = '×'; x.title = '移除';
    x.onclick = function(){ AI_IMGS.splice(i, 1); aiRenderThumbs(); };
    d.appendChild(im); d.appendChild(x); box.appendChild(d);
  });
}
function aiAddImage(file){
  if(!file || !/^image\//.test(file.type || '') || AI_IMGS.length >= 3) return;
  var fr = new FileReader();
  fr.onload = function(){
    var im = new Image();
    im.onload = function(){
      var s = Math.min(1, 1024 / Math.max(im.width, im.height));
      var c = document.createElement('canvas');
      c.width = Math.max(1, Math.round(im.width * s));
      c.height = Math.max(1, Math.round(im.height * s));
      c.getContext('2d').drawImage(im, 0, 0, c.width, c.height);
      AI_IMGS.push(c.toDataURL('image/jpeg', 0.75));
      aiRenderThumbs();
    };
    im.src = fr.result;
  };
  fr.readAsDataURL(file);
}
function aiSend(){
  if(AI_BUSY) return;
  var inp = document.querySelector('.ai-input');
  var text = inp ? inp.value.trim() : '';
  if(!text && !AI_IMGS.length) return;
  var imgs = AI_IMGS.slice();
  aiAddMsg('user', text, imgs);
  AI_PENDING = aiAddMsg('bot', '正在思考…');
  AI_LAST_TEXT = text;
  post({type:'ai_chat', data:{
    history:AI_HIST.slice(), text:text, images:imgs,
    code:(document.querySelector('.edit-code') || {}).value || '',
    caption:(document.querySelector('.edit-cap') || {}).value || ''
  }});
  AI_IMGS = []; aiRenderThumbs();
  if(inp) inp.value = '';
  aiSetBusy(true);
}
function applyAiChatResult(d){
  aiSetBusy(false);
  if(AI_PENDING && AI_PENDING.parentNode) AI_PENDING.remove();
  AI_PENDING = null;
  if(!d || !d.ok){
    aiAddMsg('bot', '助手出错：' + String((d && d.error) || '未知错误'), [], true);
    return;
  }
  var reply = String(d.reply || '（没有回复）');
  AI_HIST.push({role:'user', text:AI_LAST_TEXT});
  AI_HIST.push({role:'assistant', text:reply});
  aiSaveChat();
  // 对话里只留自然语言；完整代码不铺在气泡里。
  var shown = reply.replace(/```[\s\S]*?```/g, '').trim();
  aiAddMsg('bot', shown || '（已生成修改代码）');
  var actions = document.querySelector('.ai-actions');
  if(actions) actions.innerHTML = '';
  // 给出完整新代码就自动替换上方代码框；是否真正替换画面仍由用户点「运行并替换这张图」决定。
  if(d.code){
    var c = document.querySelector('.edit-code');
    if(c){ c.value = d.code; c.scrollTop = 0; c.focus(); }
    setAiChatStatus({text:'已把新代码填入上方代码框，点「运行并替换这张图」生效'});
  }
}
function openCodeEditor(d){
  if(!d) return;
  var code = String(d.code || '');
  if(!code.trim()){
    if(window.console) console.warn('这条交互图没有保存代码，无法在本地改'); return;
  }
  AI_HIST = []; AI_IMGS = []; AI_BUSY = false; AI_PENDING = null; AI_LAST_TEXT = '';
  AI_CTX = {url:String(d.url || ''), index:(d.index === undefined ? null : d.index)};
  var m = modal('改代码 · 本地重绘',
    '<div class="ds-field"><label>图注（支持 $...$）</label><input class="ds-input edit-cap" value=""></div>'+
    '<div class="ds-field"><label>生成的代码（改完点运行，直接在本机重新执行）</label>'+
    '<textarea class="ds-textarea ds-code edit-code" spellcheck="false"></textarea></div>'+
    '<div class="ds-ai"><div class="ai-head">助手<span class="ai-actions"></span></div>'+
    '<div class="ai-log"></div><div class="ai-thumbs"></div>'+
    '<div class="ai-compose"><textarea class="ds-textarea ai-input" placeholder="问问助手，或直接粘贴截图指出要改哪里"></textarea>'+
    '<button type="button" class="ai-send">发送</button></div>'+
    '<div class="ai-status"></div></div>');
  var cap = m.body.querySelector('.edit-cap');
  var codeEl = m.body.querySelector('.edit-code');
  cap.value = String(d.caption || '');
  codeEl.value = code;
  // 恢复这条图之前保存过的助手对话（DOM 建好后再渲染气泡）；图片不持久化，只留文字
  (Array.isArray(d.chat) ? d.chat : []).forEach(function(x){
    if(!x) return;
    var role = x.role === 'assistant' ? 'assistant' : 'user';
    var txt = String(x.text || '');
    if(txt){ AI_HIST.push({role:role, text:txt}); aiAddMsg(role, txt); }
  });
  var input = m.body.querySelector('.ai-input');
  input.onkeydown = function(e){
    if(e.key === 'Enter' && !e.shiftKey && !e.ctrlKey && !e.metaKey){ e.preventDefault(); aiSend(); }
  };
  input.addEventListener('paste', function(e){
    var items = (e.clipboardData || {}).items || [];
    var found = false;
    Array.prototype.forEach.call(items, function(it){
      if(it && /^image\//.test(it.type || '')){
        var f = it.getAsFile(); if(f){ aiAddImage(f); found = true; }
      }
    });
    if(found) e.preventDefault();
  });
  m.body.querySelector('.ai-send').onclick = aiSend;
  m.actions.appendChild(dsButton('复制代码', false, function(){ post({type:'copy', data:codeEl.value}); }));
  m.actions.appendChild(dsButton('运行并替换这张图', true, function(){
    post({type:'viser_rerun', data:{code:codeEl.value, caption:cap.value,
      url:d.url || '', index:(d.index===undefined ? null : d.index)}});
    m.mask.remove();
  }));
  codeEl.focus();
}

// ---------------- 操作 ----------------
function showWelcome(){
  clearAll();
  var it = {id:'welcome', kind:'notice', data:{}};
  items.push(it);
  var el = document.createElement('div'); el.className='msg';
  el.appendChild(buildWelcome());
  it.el = el;
  spacer.appendChild(el);
}
function buildWelcome(){
  var w = document.createElement('div'); w.className='welcome';
  var h = document.createElement('h1'); h.textContent='有什么可以帮你？';
  var p = document.createElement('p'); p.textContent='在下方输入框提问，开始与 DeepSeek 对话。';
  w.appendChild(h); w.appendChild(p);
  return w;
}

function renderHistory(data){
  clearAll();
  var msgs = (data && data.messages) || [];
  var lastAssistant = -1;
  msgs.forEach(function(m, idx){
    if(m.role==='user'){
      items.push({id:'h'+idx, kind:'user', data:{text:m.content||'', files:m.files||[], quotes:m.quotes||[], index:m.index!==undefined?m.index:null}});
    }else if(m.role==='assistant'){
      lastAssistant = items.length;
      items.push({id:'h'+idx, kind:'assistant', data:{
        model:m.model||'', time:m.time||'', content:m.content||'', reasoning:m.reasoning||'',
        notes:m.notes||[], citations:m.citations||[], sources:m.sources||[], footer:m.footer||'', cost:m.cost||'',
        index:(m.index!==undefined?m.index:null), regen:false, plots:m.plots||[],
        visers:m.visers||[]
      }});
    }else{
      items.push({id:'h'+idx, kind:'notice', data:{text:m.text||''}});
    }
  });
  // 最后一条助手消息支持"重新生成"
  if(lastAssistant >= 0 && items[lastAssistant]){
    items[lastAssistant].data.regen = true;
  }
  initialRender();
  requestAnimationFrame(function(){ scrollToEnd(); });
}

function addNotice(data){
  addItem({id:'n'+items.length, kind:'notice', data:data||{}});
}

function addUser(d){
  dismissWelcome();
  addItem({id:d.id, kind:'user', data:d});
}

function dismissWelcome(){
  for(var i=0;i<items.length;i++){
    if(items[i].id==='welcome'){
      if(items[i].el) items[i].el.remove();
      items.splice(i,1);
      break;
    }
  }
}

function beginAssistant(d){
  dismissWelcome();
  // 新回复开始：清除上一条助手消息的"重新生成"标记
  for(var i=items.length-1;i>=0;i--){
    if(items[i].kind==='assistant' && items[i].data.regen){
      items[i].data.regen = false;
      if(items[i].el){ var ne=buildMsgEl(items[i]); items[i].el.replaceWith(ne); items[i].el=ne; }
      break;
    }
  }
  addItem({id:d.id, kind:'assistant', data:{
    model:d.model||'', time:d.time||'', content:'', reasoning:'', notes:[], citations:[],
    streaming:true, regen:false, index:(d.index!==undefined?d.index:null)
  }});
}

function appendReasoning(d){
  var it = findItem(d.id); if(!it) return;
  it.data.reasoning = (it.data.reasoning||'') + d.text;
  var el = it.el;
  if(!el) return;
  if(!it._reasonBox){
    // 流式中首次出现思考：动态创建折叠块，插在正文之前
    var wrap = document.createElement('div'); wrap.className='reason-wrap';
    var toggle = document.createElement('button'); toggle.className='reason-toggle';
    var arrow = document.createElement('span'); arrow.className='arrow'; arrow.textContent='▾';
    var tlabel = document.createElement('span'); tlabel.textContent=' 思考过程 · 0 字（进行中）';
    toggle.appendChild(arrow); toggle.appendChild(tlabel);
    var box = document.createElement('div'); box.className='reason-box'; box.textContent='';
    wrap.appendChild(toggle); wrap.appendChild(box);
    toggle.onclick=function(){
      if(box.classList.contains('hidden')){ box.classList.remove('hidden'); arrow.textContent='▾'; }
      else{ box.classList.add('hidden'); arrow.textContent='▸'; }
    };
    var head = el.querySelector('.asst-head');
    head.insertAdjacentElement('afterend', wrap);
    it._reasonBox = box; it._reasonLabel = tlabel; it._reasonArrow = arrow;
  }
  if(!it._reasonBox.classList.contains('hidden')) it._reasonBox.textContent = it.data.reasoning;
  it._reasonLabel.textContent = ' 思考过程 · '+it.data.reasoning.length+' 字（进行中）';
}
// 流式增量渲染：已闭合的 ```mermaid 块立即出图，未闭合的尾部保持源码文本。
// 用签名缓存避免每来一个 token 都重建整段 DOM（只在块数量/源码长度变化时重建）。
function streamMermaidBody(it){
  var body = it._bodyEl;
  if(!body) return;
  var text = it.data.content || '';
  if(!MM.enabled || !text){ body.textContent = stripViserTokens(stripPlotTokens(text)); it._mmStream = null; return; }
  var re = /```(?:mermaid|mmd|mermaidjs)[ \t]*\r?\n([\s\S]*?)```/gi;
  var blocks = [], m;
  while((m = re.exec(text)) !== null){
    blocks.push({start:m.index, end:m.index + m[0].length, src:m[1]});
  }
  if(!blocks.length){ body.textContent = stripViserTokens(stripPlotTokens(text)); it._mmStream = null; return; }
  var sig = blocks.length + '|' + blocks.map(function(b){ return b.src.length; }).join(',');
  var st = it._mmStream;
  if(!st || st.sig !== sig){
    var html = '', pos = 0;
    blocks.forEach(function(b){
      html += esc(text.slice(pos, b.start)) + mermaidCardHtml(b.src);
      pos = b.end;
    });
    html += '<span class="mm-tail"></span>';
    st = it._mmStream = {sig:sig, tail:null};
    body.innerHTML = html;
    bindMermaid(body);
    st.tail = body.querySelector('.mm-tail');
  }
  if(st.tail) st.tail.textContent = stripPlotTokens(text.slice(blocks[blocks.length-1].end));
}
function appendContent(d){
  var it = findItem(d.id); if(!it) return;
  it.data.content = (it.data.content||'') + d.text;
  if(!it._bodyEl) return;
  if(MM.enabled) streamMermaidBody(it);
  else it._bodyEl.textContent = stripViserTokens(stripPlotTokens(it.data.content));
}
function appendNote(d){
  var it = findItem(d.id); if(!it) return;
  it.data.notes = it.data.notes||[];
  it.data.notes.push(d.text);
  renderNotes(it);
}
function endAssistant(d){
  var it = findItem(d.id); if(!it) return;
  it.data.streaming = false;
  it.data.content = d.content || it.data.content || '';
  it.data.reasoning = d.reasoning || it.data.reasoning || '';
  it.data.notes = d.notes || it.data.notes || [];
  it.data.citations = d.citations || [];
  it.data.footer = d.footer || '';
  it.data.cost = d.cost || '';
  it.data.regen = d.regen !== false;
  it.data.error = !!d.error;
  it.data.plots = d.plots || it.data.plots || [];
  it.data.visers = d.visers || it.data.visers || [];
  // 重新构建该条消息（Markdown 渲染），原位替换
  var newEl = buildMsgEl(it);
  if(it.el){ it.el.replaceWith(newEl); }
  else { spacer.appendChild(newEl); }
  it.el = newEl;
  if(stickBottom) scrollToEnd();
  updateToBottom();
}
function setSpeakState(d){
  var it = findItem(d.id); if(!it) return;
  it._speakState = d.state;
  if(it._speakBtn){
    if(d.state==='loading') it._speakBtn.textContent='合成中…';
    else if(d.state==='playing'){ it._speakBtn.textContent='■ 停止'; it._speakBtn.classList.add('active'); }
    else{ it._speakBtn.textContent='朗读'; it._speakBtn.classList.remove('active'); }
  }
}
function markError(d){
  var it = findItem(d.id); if(!it) return;
  it.data.error = true; it.data.streaming = false; it.data.content = d.text||it.data.content||'';
  var ne = buildMsgEl(it);
  if(it.el){ it.el.replaceWith(ne); }
  else { spacer.appendChild(ne); }
  it.el = ne;
}
function findItem(id){
  for(var i=0;i<items.length;i++){ if(items[i].id===id) return items[i]; }
  return null;
}

// ---------------- KaTeX 数学公式 ----------------
// 与 mermaid 同一套离线投递：Python 侧把引擎和样式表分块 postMessage 过来，
// 前端拼接后注入。样式表里的 20 个 woff2 字体已经转成 data URI，无需外部请求。
var KX = { ready:false, cssParts:[], cssTotal:0, cssGot:0, parts:[], total:0, got:0 };

function katexChunk(d){
  d = d || {};
  if((d.kind || 'js') === 'css'){
    if(!d.total) return;
    if(KX.cssTotal && KX.cssTotal !== d.total) return;
    KX.cssTotal = d.total;
    if(KX.cssParts[d.i] === undefined) KX.cssGot++;
    KX.cssParts[d.i] = d.text || '';
    if(KX.cssGot >= KX.cssTotal) katexCssBoot();
    return;
  }
  if(KX.ready || !d.total) return;
  KX.total = d.total;
  if(KX.parts[d.i] === undefined) KX.got++;
  KX.parts[d.i] = d.text || '';
  if(KX.got >= KX.total) katexBoot();
}
function katexCssBoot(){
  if(document.getElementById('katex-css')) return;
  var st = document.createElement('style');
  st.id = 'katex-css';
  st.textContent = KX.cssParts.join('');
  (document.head || document.body).appendChild(st);
  KX.cssParts = [];
}
function katexBoot(){
  try{
    var src = KX.parts.join('');
    KX.parts = [];
    // 与 mermaid 同样的坑：UMD 以 "use strict" 开头，eval 不会把顶层 var 挂到全局
    var s = document.createElement('script');
    s.textContent = src;
    (document.head || document.body).appendChild(s);
    if(s.parentNode) s.parentNode.removeChild(s);
    if(!window.katex) return;
    KX.ready = true;
    // 引擎就绪后补渲染已经上屏的公式
    document.querySelectorAll('.math-block[data-tex]').forEach(renderMathBlock);
    document.querySelectorAll('.kx-inline[data-tex]').forEach(renderMathInline);
    document.querySelectorAll('g.kxfig').forEach(function(g){ kxFigApply(g); });
  }catch(e){
    KX.ready = false;
  }
}
// KaTeX 未就绪（或彻底加载失败）时的降级：把常见 LaTeX 转成可读纯文本，
// 绝不让 $ 当货币符号露出来；引擎就绪后 katexBoot 会把占位替换成真公式。
var KX_GREEK = {'alpha':'α','beta':'β','gamma':'γ','delta':'δ','epsilon':'ε','varepsilon':'ε',
  'zeta':'ζ','eta':'η','theta':'θ','iota':'ι','kappa':'κ','lambda':'λ','mu':'μ','nu':'ν',
  'xi':'ξ','pi':'π','rho':'ρ','sigma':'σ','tau':'τ','upsilon':'υ','phi':'φ','chi':'χ',
  'psi':'ψ','omega':'ω','Gamma':'Γ','Delta':'Δ','Theta':'Θ','Lambda':'Λ','Xi':'Ξ',
  'Pi':'Π','Sigma':'Σ','Phi':'Φ','Psi':'Ψ','Omega':'Ω'};
var KX_SYM = {'cdot':'·','times':'×','div':'÷','pm':'±','mp':'∓','in':'∈','notin':'∉',
  'to':'→','rightarrow':'→','leftarrow':'←','Rightarrow':'⇒','Leftarrow':'⇐',
  'Leftrightarrow':'⇔','infty':'∞','le':'≤','leq':'≤','ge':'≥','geq':'≥','ne':'≠','neq':'≠',
  'approx':'≈','equiv':'≡','propto':'∝','partial':'∂','nabla':'∇','forall':'∀','exists':'∃',
  'mathbb':'','mathcal':'','mathrm':'','mathbf':'','quad':' ','qquad':'  ',',':' ',';':' ','!':''};
var KX_SUP = {'0':'⁰','1':'¹','2':'²','3':'³','4':'⁴','5':'⁵','6':'⁶','7':'⁷','8':'⁸','9':'⁹',
  '+':'⁺','-':'⁻','=':'⁼','(':'⁽',')':'⁾','n':'ⁿ','i':'ⁱ','x':'ˣ'};
var KX_SUB = {'0':'₀','1':'₁','2':'₂','3':'₃','4':'₄','5':'₅','6':'₆','7':'₇','8':'₈','9':'₉',
  '+':'₊','-':'₋','=':'₌','(':'₍',')':'₎','n':'ₙ','i':'ᵢ','x':'ₓ'};
function texFallback(tex){
  var s = String(tex == null ? '' : tex);
  s = s.replace(/\\frac\{([^{}]*)\}\{([^{}]*)\}/g, '$1/$2');
  s = s.replace(/\\dfrac\{([^{}]*)\}\{([^{}]*)\}/g, '$1/$2');
  s = s.replace(/\\sqrt\{([^{}]*)\}/g, '√($1)');
  s = s.replace(/\\text\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\operatorname\{([^{}]*)\}/g, '$1');
  s = s.replace(/\\(mathbb|mathcal|mathrm|mathbf|text|operatorname)\{([^{}]*)\}/g, '$2');
  s = s.replace(/\^\{([^{}]*)\}/g, function(_, a){
    return a.split('').map(function(c){ return KX_SUP[c] || c; }).join(''); });
  s = s.replace(/_\\{([^{}]*)\\}/g, function(_, a){ return a; });
  s = s.replace(/_\{([^{}]*)\}/g, function(_, a){
    return a.split('').map(function(c){ return KX_SUB[c] || c; }).join(''); });
  s = s.replace(/\^([A-Za-z0-9+\-=])/g, function(_, c){ return KX_SUP[c] || c; });
  s = s.replace(/_([A-Za-z0-9+\-=])/g, function(_, c){ return KX_SUB[c] || c; });
  s = s.replace(/\\([A-Za-z]+)/g, function(all, cmd){
    if(KX_GREEK[cmd] !== undefined) return KX_GREEK[cmd];
    if(KX_SYM[cmd] !== undefined) return KX_SYM[cmd];
    return cmd;   // 未知命令去掉反斜杠，至少不是源码样子
  });
  s = s.replace(/\\([^A-Za-z])/g, function(_, c){ return KX_SYM[c] !== undefined ? KX_SYM[c] : c; });
  s = s.replace(/[{}]/g, '');
  return s;
}
function mathBlockHtml(tex){
  return '<div class="math-block" data-tex="' + esc(tex) + '">' + esc(texFallback(tex)) + '</div>';
}
function renderMathBlock(el){
  if(!el || el._kxDone) return;
  var tex = el.getAttribute('data-tex') || '';
  if(!tex) return;
  if(!KX.ready || !window.katex) return;   // 引擎没就绪时保留原文，等 katexBoot 补渲染
  try{
    window.katex.render(tex, el, {displayMode:true, throwOnError:false, strict:'ignore', trust:false});
    el._kxDone = true;
    el.classList.add('kx-done');
  }catch(e){
    el._kxDone = true;   // 渲染异常保留源码，不反复重试
  }
}
function renderMathInline(el){
  if(!el || el._kxDone) return;
  var tex = el.getAttribute('data-tex') || '';
  if(!tex || !KX.ready || !window.katex) return;
  try{
    window.katex.render(tex, el, {displayMode:false, throwOnError:false, strict:'ignore', trust:false});
    el._kxDone = true;
  }catch(e){
    el._kxDone = true;
  }
}

// 行内公式：$...$ 与 \(...\)。货币写法（$5 和 $10）靠"首尾不能是空白"过滤掉。
var KX_INLINE_RE = /\$([^\n$]{1,400}?)\$|\\\(([\s\S]{1,400}?)\\\)/g;
var KX_SKIP_TAGS = {PRE:1, CODE:1, SCRIPT:1, STYLE:1, TEXTAREA:1, INPUT:1, SVG:1};

function kxAncestorSkipped(node){
  var p = node.parentNode;
  while(p && p.nodeType === 1){
    if(KX_SKIP_TAGS[p.tagName]) return true;
    var cn = typeof p.className === 'string' ? p.className : '';
    if(cn.indexOf('katex') >= 0 || cn.indexOf('mm-stage') >= 0 || cn.indexOf('mm-code') >= 0 || cn.indexOf('mm-head') >= 0) return true;
    if(cn.indexOf('math-block') >= 0 || cn.indexOf('kx-inline') >= 0) return true;
    p = p.parentNode;
  }
  return false;
}
function kxInlineHtml(text){
  var out = '', pos = 0, m, hit = false;
  KX_INLINE_RE.lastIndex = 0;
  while((m = KX_INLINE_RE.exec(text)) !== null){
    var tex = (m[1] !== undefined ? m[1] : m[2]) || '';
    // 首尾空白、纯数字（$1,000）都不当公式
    // 货币过滤：只挡单个数字（$5$），别把 $1,2$ / $0.5,1$ 这种数字列表也毙掉
    if(!tex.trim() || /^\s|\s$/.test(tex) || /^\d+(\.\d+)?$/.test(tex)){
      KX_INLINE_RE.lastIndex = m.index + 1;
      continue;
    }
    out += esc(text.slice(pos, m.index));
    // 先填降级文本：引擎没来也不会露出 $...$ 或空白，来了再原地替换成真公式
    out += '<span class="kx-inline" data-tex="' + esc(tex) + '">' + esc(texFallback(tex)) + '</span>';
    pos = m.index + m[0].length;
    hit = true;
  }
  if(!hit) return null;
  out += esc(text.slice(pos));
  return out;
}
function bindMath(root){
  if(!root) return;
  root.querySelectorAll('.math-block[data-tex]').forEach(renderMathBlock);
  // 即使引擎没就绪也要把 $...$ 包成占位（带降级文本），否则 katexBoot 补渲染时找不到它们
  var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  var nodes = [], n;
  while((n = walker.nextNode())) nodes.push(n);
  nodes.forEach(function(node){
    var text = node.nodeValue || '';
    if(text.indexOf('$') < 0 && text.indexOf('\\(') < 0) return;
    if(kxAncestorSkipped(node)) return;
    var html = kxInlineHtml(text);
    if(!html) return;
    var tmp = document.createElement('span');
    tmp.innerHTML = html;
    var frag = document.createDocumentFragment();
    while(tmp.firstChild) frag.appendChild(tmp.firstChild);
    if(node.parentNode) node.parentNode.replaceChild(frag, node);
  });
  root.querySelectorAll('.kx-inline[data-tex]').forEach(renderMathInline);
}

// ---------------- Mermaid ----------------
// 引擎体积约 3.5MB，超过 WebView2 NavigateToString 的 2MB 限制，
// 由 Python 侧分块 postMessage 下发，收齐后一次性注入全局。
var MM = {
  ready:false, chunks:[], total:0, dark:false, enabled:true,
  seq:0,           // 唯一渲染 id
  cache:{},        // src|theme -> svg（成功结果缓存，流式增量复用）
  cards:[]         // 当前活跃的图表卡片 {wrap, src, svg, view, scale, tx, ty}
};

function mmConfig(){
  return {
    startOnLoad:false,
    securityLevel:'strict',
    theme: MM.dark ? 'dark' : 'default',
    fontFamily:'"Microsoft YaHei UI","Microsoft YaHei","Segoe UI",sans-serif',
    flowchart:{ htmlLabels:true, curve:'basis' },
    suppressErrorRendering:true
  };
}
function setTheme(dark){
  MM.dark = !!dark;
  document.body.classList.toggle('dark', MM.dark);
  if(MM.ready && window.mermaid){
    try{ window.mermaid.initialize(mmConfig()); }catch(e){}
    // 主题变了，旧缓存的 SVG 配色不对，清掉重绘所有可见卡片
    MM.cache = {};
    MM.cards.forEach(function(c){ if(c.wrap && c.wrap.isConnected) mmRender(c, c.src); });
  }
}
function setMermaidEnabled(d){
  var on = (d === undefined || d === null) ? true : (typeof d === 'object' ? !!d.enabled : !!d);
  MM.enabled = on;
  if(!on){
    // 关闭开关：把已渲染的卡片整体降级为源码（普通代码块）展示
    MM.cards.forEach(function(c){
      if(c.wrap && c.wrap.isConnected) switchMermaidView(c, 'code', true);
    });
  }
}
function mermaidChunk(d){
  d = d || {};
  if(MM.ready || !d.total) return;
  MM.total = d.total;
  MM.chunks[d.i] = d.text || '';
  var got = 0;
  for(var i=0;i<MM.total;i++){ if(MM.chunks[i] !== undefined) got++; }
  if(got === MM.total) mermaidBoot();
}
function mermaidBoot(){
  try{
    var src = MM.chunks.join('');
    MM.chunks = [];
    // 必须用 <script> 节点注入：mermaid UMD 以 "use strict" 开头，
    // 用 eval 时其顶层 var 不会挂到全局，导致末尾 globalThis.__esbuild... 读不到。
    var s = document.createElement('script');
    s.textContent = src;
    (document.head || document.body).appendChild(s);
    if(s.parentNode) s.parentNode.removeChild(s);
    if(!window.mermaid){ MM.ready = false; return; }
    window.mermaid.initialize(mmConfig());
    MM.ready = true;
    // 引擎就绪后，补渲染已经出现的图表节点
    document.querySelectorAll('.mm-wrap[data-src]').forEach(function(w){
      var c = w._mmCard;
      if(c && !c.svg) mmRender(c, c.src);
    });
  }catch(e){
    MM.ready = false;
    document.querySelectorAll('.mm-wrap[data-src]').forEach(function(w){ mmShowError(w, e); });
  }
}
function isMermaidLang(lang){
  var l = String(lang||'').trim().toLowerCase();
  return l === 'mermaid' || l === 'mmd' || l === 'mermaidjs';
}

// 生成图表卡片占位 HTML。源码用 textContent 写入，杜绝属性注入。
function mermaidCardHtml(src){
  var div = document.createElement('div');
  div.className = 'mm-wrap';
  div.innerHTML =
    '<div class="mm-head">'+
      '<span class="mm-tag">MERMAID</span>'+
      '<div class="mm-tabbar">'+
        '<button type="button" class="mm-tab on" data-mm-view="chart">图表</button>'+
        '<button type="button" class="mm-tab" data-mm-view="code">代码</button>'+
      '</div>'+
      '<div class="mm-tools">'+
        '<button type="button" class="mm-tool" data-mm-act="zoomout" title="缩小">−</button>'+
        '<button type="button" class="mm-tool" data-mm-act="zoomfit" title="适应">适应</button>'+
        '<button type="button" class="mm-tool" data-mm-act="zoomin" title="放大">＋</button>'+
        '<button type="button" class="mm-tool" data-mm-act="full" title="全屏查看">⛶ 全屏</button>'+
        '<button type="button" class="mm-tool" data-mm-act="export" title="导出 SVG">导出 SVG</button>'+
        '<button type="button" class="mm-tool" data-mm-act="copy" title="复制源码">复制</button>'+
      '</div>'+
    '</div>'+
    '<div class="mm-stage"><div class="mm-canvas"></div>'+
    '</div>'+
    '<pre class="mm-code"><code></code></pre>';
  div.querySelector('.mm-code code').textContent = src;
  div.setAttribute('data-src', src);
  return div.outerHTML;
}

// 给一个占位节点绑定卡片状态与交互；返回状态对象
function bindMermaidCard(wrap){
  if(wrap._mmCard) return wrap._mmCard;
  var src = wrap.getAttribute('data-src') || '';
  var card = {wrap:wrap, src:src, svg:null, err:null, view:'chart', scale:1, tx:0, ty:0};
  wrap._mmCard = card;
  MM.cards.push(card);
  bindCardInteraction(card);
  if(MM.ready && window.mermaid && !card.svg) mmRender(card, src);
  return card;
}

// 图表卡片交互（缩放/平移/全屏/导出/复制），mermaid 卡片和 Python 绘图卡片共用
function bindCardInteraction(card){
  var wrap = card.wrap;

  var codeBtn = wrap.querySelector('[data-mm-view="code"]');
  var chartBtn = wrap.querySelector('[data-mm-view="chart"]');
  if(codeBtn) codeBtn.onclick = function(){ switchMermaidView(card, 'code'); };
  if(chartBtn) chartBtn.onclick = function(){ switchMermaidView(card, 'chart'); };

  wrap.querySelectorAll('[data-mm-act]').forEach(function(btn){
    btn.onclick = function(ev){
      ev.preventDefault();
      var act = btn.getAttribute('data-mm-act');
      if(act === 'copy'){
        post({type:'copy', data:card.src});
        var old = btn.textContent; btn.textContent = '已复制';
        setTimeout(function(){ btn.textContent = old; }, 1000);
      }else if(act === 'zoomout'){ mmZoom(card, 1/1.25); }
      else if(act === 'zoomin'){ mmZoom(card, 1.25); }
      else if(act === 'zoomfit'){ mmFit(card); }
      else if(act === 'full'){ mmFullscreen(card); }
      else if(act === 'export'){ mmExport(card); }
    };
  });

  // 滚轮缩放 + 拖拽平移
  var stage = wrap.querySelector('.mm-stage');
  if(stage){
    stage.addEventListener('wheel', function(e){
      if(!card.svg) return;
      // 不拦截普通滚轮：鼠标停在图上时还要能上下翻页；Ctrl/⌘ + 滚轮才缩放
      if(!(e.ctrlKey || e.metaKey)) return;
      e.preventDefault();
      mmZoom(card, e.deltaY < 0 ? 1.1 : 1 / 1.1);
    }, {passive:false});
    var dragging = false, sx=0, sy=0, ox=0, oy=0;
    stage.addEventListener('mousedown', function(e){
      if(!card.svg || e.button !== 0) return;
      dragging = true; sx=e.clientX; sy=e.clientY; ox=card.tx; oy=card.ty;
      stage.classList.add('grabbing');
      e.preventDefault();
    });
    document.addEventListener('mousemove', function(e){
      if(!dragging) return;
      card.tx = ox + (e.clientX - sx); card.ty = oy + (e.clientY - sy);
      mmApplyTransform(card);
    });
    document.addEventListener('mouseup', function(){
      if(dragging){ dragging=false; stage.classList.remove('grabbing'); }
    });
    stage.addEventListener('dblclick', function(){ mmFit(card); });
    // 卡片在懒加载/折叠状态下先被创建时量不到尺寸，等它真正有宽度再"适应"一次
    if(window.ResizeObserver){
      var ro = new ResizeObserver(function(){
        if(card._needsFit && card.svg && stage.clientWidth) mmFit(card);
      });
      ro.observe(stage);
    }
  }
}

function bindMermaid(root){
  if(!root) return;
  root.querySelectorAll('.mm-wrap[data-src]').forEach(bindMermaidCard);
}

function mmRender(card, src){
  if(!MM.ready || !window.mermaid) return;  // 引擎未就绪时保留源码占位，等 mermaidBoot 补渲染
  var key = src + '\u0000' + (MM.dark ? 'dark' : 'light');
  var errBox = card.wrap.querySelector('.mm-error');
  if(errBox) errBox.remove();
  if(MM.cache[key] !== undefined){
    card.svg = MM.cache[key];
    card.err = null;
    paintMermaid(card);
    return;
  }
  var id = 'mm-graph-' + (++MM.seq);
  try{
    var result = window.mermaid.render(id, src);
    // Mermaid 10+/11 返回 Promise；老版本返回字符串
    if(result && typeof result.then === 'function'){
      result.then(function(res){ mmOnRendered(card, src, key, res.svg); })
            .catch(function(e){ mmFail(card, e); });
    }else{
      mmOnRendered(card, src, key, result);
    }
  }catch(e){ mmFail(card, e); }
}
function mmOnRendered(card, src, key, svg){
  // src 可能被流式更新，只有仍是当前源码才上屏
  if(card.src !== src || !card.wrap.isConnected) return;
  MM.cache[key] = svg;
  card.svg = svg;
  card.err = null;
  paintMermaid(card);
}
// mermaid 默认输出 width="100%"，如果直接拿它当像素值，fit 会算错（100px），
// 结果是缩放比例失真、卡片一片空白。按 viewBox 把尺寸落成具体数值。
function normalizeSvgSize(svg){
  if(!svg) return;
  var wAttr = String(svg.getAttribute('width') || '');
  var hAttr = String(svg.getAttribute('height') || '');
  if(wAttr.indexOf('%') < 0 && hAttr.indexOf('%') < 0) return;
  var vb = String(svg.getAttribute('viewBox') || '').trim().split(/[\s,]+/);
  if(vb.length !== 4) return;
  var w = parseFloat(vb[2]), h = parseFloat(vb[3]);
  if(!w || !h) return;
  svg.setAttribute('width', w);
  svg.setAttribute('height', h);
  if(!svg.style.maxWidth) svg.style.maxWidth = 'none';
}

function paintMermaid(card){
  var canvas = card.wrap.querySelector('.mm-canvas');
  if(!canvas || !card.svg) return false;
  if(!canvas.querySelector('svg')) canvas.innerHTML = card.svg;
  normalizeSvgSize(canvas.querySelector('svg'));
  bindFigMath(canvas);        // 图里的 $...$ 用 KaTeX 排（引擎没就绪会挂起等 boot）
  mmFit(card);
  var stage = card.wrap.querySelector('.mm-stage');
  return !!(stage && stage.clientWidth);   // false = 还没布局好，调用方稍后重试
}

// ---------------- 图内数学：foreignObject + KaTeX ----------------
// dsplot 在 Python 侧生成 SVG，跑不了 TeX，所以带 $...$ 的标注会输出成：
//   <g class="kxfig" data-tex="..." data-x/y/size/anchor/color/op> <text class="kxfig-fb">降级文本</text> </g>
// 这里量好 KaTeX 的宽高与基线，换成 foreignObject 塞进 SVG，屏幕上就是真 LaTeX。
// 和正文保持同一套字体栈：直接读 .asst-body 的计算值，
// 少一个兜底字体就会让中文宽度差 1px，混排时看得出错位。
var _kxFigFont = '', _kxFigFontKey = null;
function kxFigFont(){
  var el = document.querySelector('.asst-body') || document.getElementById('viewport');
  var raw = el ? getComputedStyle(el).fontFamily : '';
  // 用户改字体后 --chat-font 会变，缓存要跟着失效，否则新画的图还按老字体量
  if(raw !== _kxFigFontKey){
    _kxFigFontKey = raw;
    _kxFigFont = raw || '"Microsoft YaHei UI","Microsoft YaHei","Segoe UI",Arial,sans-serif';
  }
  return _kxFigFont;
}

function kxFigHtml(text){
  var out = '', i = 0, m, re = /\$([^$]+)\$/g;
  while((m = re.exec(text))){
    out += esc(text.slice(i, m.index));
    try{
      // 与正文一致：公式同样包一层 .kx-inline（inline-block + baseline），
      // 否则行盒与基线会有零点几像素的差，和中文混排时表现为"公式跑偏"。
      out += '<span class="kx-inline">'
        + window.katex.renderToString(m[1], {displayMode:false, throwOnError:false, strict:'ignore', trust:false})
        + '</span>';
    }catch(e){ out += esc(m[1]); }
    i = m.index + m[0].length;
  }
  return out + esc(text.slice(i));
}

// 量尺寸与上屏用同一份 style / 同一段 HTML，
// 保证 foreignObject 里的行盒和量的时候完全一致（基线才不会差 1px）。
function kxFigStyle(size, color, op){
  return 'margin:0;padding:0;border:0;white-space:nowrap;overflow:visible;'
    + 'font-family:' + kxFigFont() + ';font-size:' + size + 'px;line-height:normal;'
    + 'color:' + (color && color !== 'currentColor' ? color : 'inherit') + ';'
    + 'opacity:' + (isNaN(op) ? 1 : op) + ';';
}

function kxFigMeasure(html, style){
  var box = document.createElement('div');
  box.style.cssText = 'position:fixed;left:-99999px;top:0;visibility:hidden;' + style;
  // 零尺寸 inline-block 的 bottom 就是这一行的基线
  box.innerHTML = '<span id="__kxprobe" style="display:inline-block;width:0;height:0;margin:0;padding:0"></span>'
    + html;
  document.body.appendChild(box);
  var probe = box.querySelector('#__kxprobe');
  var pr = probe.getBoundingClientRect(), br = box.getBoundingClientRect();
  var res = { w: br.width, h: br.height, asc: pr.bottom - br.top };
  document.body.removeChild(box);
  return res;
}

function kxFigApply(g){
  if(!g || g._kxFigDone) return true;
  if(!KX.ready || !window.katex) return false;       // 引擎没好，保留降级文本
  var tex = g.getAttribute('data-tex') || '';
  if(tex.indexOf('$') < 0) { g._kxFigDone = true; return true; }
  var size = parseFloat(g.getAttribute('data-size') || '13') || 13;
  var anchor = g.getAttribute('data-anchor') || 'middle';
  var color = g.getAttribute('data-color') || '';
  var op = parseFloat(g.getAttribute('data-op') || '1');
  var x = parseFloat(g.getAttribute('data-x') || '0');
  var y = parseFloat(g.getAttribute('data-y') || '0');
  var html = kxFigHtml(tex);
  var style = kxFigStyle(size, color, op);
  var m = kxFigMeasure(html, style);
  if(!m.w || !m.h) return false;

  var fo = g.querySelector('foreignObject.kxfig-fo');
  if(!fo){
    fo = document.createElementNS('http://www.w3.org/2000/svg', 'foreignObject');
    fo.setAttribute('class', 'kxfig-fo');
    g.appendChild(fo);
  }
  // 框体就是量出来的尺寸，不加 padding：多出来的 1.5px 会让居中的标注整体偏 0.75px
  var left = anchor === 'start' ? x : (anchor === 'end' ? x - m.w : x - m.w / 2);
  fo.setAttribute('x', left);
  fo.setAttribute('y', y - m.asc);
  fo.setAttribute('width', m.w);
  fo.setAttribute('height', m.h);
  fo.setAttribute('overflow', 'visible');
  if(!fo.style.overflow) fo.style.overflow = 'visible';

  var div = document.createElementNS('http://www.w3.org/1999/xhtml', 'div');
  div.setAttribute('style', style);
  div.innerHTML = html;
  while(fo.firstChild) fo.removeChild(fo.firstChild);
  fo.appendChild(div);
  var fb = g.querySelector('.kxfig-fb');
  if(fb) fb.style.display = 'none';                  // 真排版上了，藏掉降级文本
  g._kxFigDone = true;
  return true;
}

// 一次没成功不代表永远不成功：KaTeX 引擎/字体可能还没就绪，量出来的宽度为 0。
// 以前失败就直接留着降级文本，于是"重新打开会话后公式没了"。这里退避重试几拍。
function bindFigMath(root){
  if(!root) return;
  var list = root.querySelectorAll ? root.querySelectorAll('g.kxfig') : [];
  var pending = [];
  list.forEach(function(g){ if(!kxFigApply(g)) pending.push(g); });
  if(!pending.length) return;
  var tries = 0;
  (function retry(){
    if(tries++ > 6) return;
    var left = [];
    pending.forEach(function(g){
      if(g.isConnected === false) return;      // 已被重建，不再管
      if(!kxFigApply(g)) left.push(g);
    });
    pending = left;
    if(pending.length) setTimeout(retry, 120 * Math.pow(1.5, tries));
  })();
}
function mmFail(card, e){
  card.err = e;
  mmShowError(card.wrap, e);
  switchMermaidView(card, 'code', true);  // 渲染失败自动回退源码
}
function mmShowError(wrap, e){
  var msg = (e && (e.message || e.str)) ? String(e.message || e.str) : '图表渲染失败';
  if(wrap.querySelector('.mm-error')) return;
  var box = document.createElement('div');
  box.className = 'mm-error';
  box.textContent = '⚠ 图表渲染失败，已显示源码：' + msg.slice(0, 300);
  var stage = wrap.querySelector('.mm-stage');
  if(stage) stage.parentNode.insertBefore(box, stage);
}
function switchMermaidView(card, view, silent){
  card.view = view;
  card.wrap.classList.toggle('show-code', view === 'code');
  var tabs = card.wrap.querySelectorAll('.mm-tab');
  tabs.forEach(function(t){ t.classList.toggle('on', t.getAttribute('data-mm-view') === view); });
  card.wrap.querySelectorAll('.mm-tools [data-mm-act]').forEach(function(b){
    if(b.getAttribute('data-mm-act') !== 'copy') b.disabled = (view === 'code');
  });
  if(!silent && view === 'chart' && card.svg) requestAnimationFrame(function(){ mmFit(card); });
}
function mmApplyTransform(card){
  var canvas = card.wrap.querySelector('.mm-canvas');
  if(canvas) canvas.style.transform = 'translate('+card.tx+'px,'+card.ty+'px) scale('+card.scale+')';
}
function mmZoom(card, factor){
  if(!card.svg) return;
  card.scale = Math.min(8, Math.max(0.15, card.scale * factor));
  mmApplyTransform(card);
}
function mmFit(card){
  if(!card.svg) return;
  var stage = card.wrap.querySelector('.mm-stage');
  var svg = card.wrap.querySelector('.mm-canvas svg');
  if(!stage || !svg) return;
  if(!stage.clientWidth){ card._needsFit = true; return; }   // 还没进文档/不可见，等 ResizeObserver 再算
  // 先清 transform 再量原始尺寸
  card.scale = 1; card.tx = 0; card.ty = 0;
  mmApplyTransform(card);
  var vb = svg.getAttribute('viewBox');
  var w = parseFloat(svg.getAttribute('width')) || (vb ? parseFloat(vb.split(/\s+/)[2]) : 0);
  var h = parseFloat(svg.getAttribute('height')) || (vb ? parseFloat(vb.split(/\s+/)[3]) : 0);
  if(!w || !h) return;
  var isPlot = card.exportName === 'plot';
  // 先定卡片宽度再量：否则按整行宽度算居中，收窄后会整体偏右
  if(isPlot){
    card.wrap.style.maxWidth = Math.round(w + 28) + 'px';
    card.wrap.style.marginLeft = 'auto';
    card.wrap.style.marginRight = 'auto';
  }
  var stageW = stage.clientWidth;
  var availW = stageW - 24;
  // 绘图按"原始尺寸"显示：只缩不放。以前允许放大 1.6 倍，画布会被撑得比气泡还宽。
  var s = Math.min(availW / w, 1);   // 一律按原始尺寸显示，只缩不放
  card.scale = Math.min(8, Math.max(0.15, s));
  // svg 现在总是从布局左边缘开始（CSS 不再居中），居中完全由 transform 负责
  card.tx = Math.max(0, (stageW - w * card.scale) / 2);
  card.ty = 0;
  if(isPlot){
    // 缩放后布局盒仍是原高度，会留一大块空白；按实际高度收一下
    stage.style.height = Math.round(h * card.scale) + 'px';
  }
  mmApplyTransform(card);
}
function mmFullscreen(card){
  if(!card.svg) return;
  var ov = document.createElement('div');
  ov.className = 'mm-full';
  ov.innerHTML =
    '<div class="mm-full-bar">'+
      '<span class="mm-tag">'+(card.label || 'MERMAID')+' · 全屏查看</span>'+
      '<div class="mm-tools">'+
        '<button type="button" class="mm-tool" data-f="out">−</button>'+
        '<button type="button" class="mm-tool" data-f="fit">适应</button>'+
        '<button type="button" class="mm-tool" data-f="in">＋</button>'+
        '<button type="button" class="mm-tool" data-f="close">关闭 ✕</button>'+
      '</div>'+
    '</div>'+
    '<div class="mm-full-stage"><div class="mm-canvas"></div>'+
      '<div class="mm-full-hint">滚轮缩放 · 拖拽平移 · Esc 退出</div></div>';
  document.body.appendChild(ov);
  var stage = ov.querySelector('.mm-full-stage');
  var canvas = ov.querySelector('.mm-canvas');
  // 全屏也复刻屏幕上这一份（带 KaTeX 的 foreignObject），否则公式会退回降级文本
  var live = card.wrap ? card.wrap.querySelector('.mm-canvas svg') : null;
  canvas.innerHTML = live ? live.outerHTML : card.svg;
  bindFigMath(canvas);
  var v = {scale:1, tx:0, ty:0};
  var ro = null;               // ResizeObserver：窗口尺寸变化时自动重排
  var autoFit = true;          // 只有"用户没手动缩放过"时才跟着窗口尺寸自动重排
  function apply(){ canvas.style.transform = 'translate('+v.tx+'px,'+v.ty+'px) scale('+v.scale+')'; }
  function doFit(){
    var svg = canvas.querySelector('svg'); if(!svg) return;
    var sw = stage.clientWidth, sh = stage.clientHeight;
    if(!sw || !sh){ setTimeout(doFit, 50); return; }   // 布局还没落定，别用 0 去算
    // 先把变换清掉再量：得到的就是 1:1 的真实占位尺寸（含超出 viewBox 的标注），
    // 比自己拼 width/height/viewBox 靠谱——那套在 mermaid 的 width="100%" 上翻过车。
    canvas.style.transform = 'none';
    var r = svg.getBoundingClientRect();
    var w = r.width, h = r.height;
    if(!w || !h){
      w = parseFloat(svg.getAttribute('width')) || 0;
      h = parseFloat(svg.getAttribute('height')) || 0;
    }
    if(!w || !h) return;
    var padX = 28, padTop = 14, padBottom = 46;   // 底部那行提示条别压住图
    var s = Math.min((sw - padX) / w, (sh - padTop - padBottom) / h, 4);
    v.scale = Math.max(0.05, s);
    v.tx = Math.max(0, (sw - w * v.scale) / 2);
    v.ty = Math.max(4, (sh - padBottom - h * v.scale) / 2);
    apply();
  }
  function fit(){ autoFit = true; doFit(); }
  function close(){ if(ro){ ro.disconnect(); ro = null; } document.removeEventListener('keydown', onKey); if(ov.parentNode) ov.remove(); }
  function onKey(e){ if(e.key === 'Escape'){ e.stopPropagation(); close(); } }
  document.addEventListener('keydown', onKey);
  ov.querySelector('[data-f="out"]').onclick = function(){ autoFit=false; v.scale=Math.max(.15,v.scale/1.2); apply(); };
  ov.querySelector('[data-f="in"]').onclick = function(){ autoFit=false; v.scale=Math.min(8,v.scale*1.2); apply(); };
  ov.querySelector('[data-f="fit"]').onclick = fit;
  ov.querySelector('[data-f="close"]').onclick = close;
  ov.addEventListener('click', function(e){ if(e.target === ov) close(); });
  stage.addEventListener('wheel', function(e){ e.preventDefault(); autoFit=false; v.scale=Math.min(8,Math.max(.15,v.scale*(e.deltaY<0?1.1:1/1.1))); apply(); }, {passive:false});
  var dragging=false,sx=0,sy=0,ox=0,oy=0;
  stage.addEventListener('mousedown', function(e){ if(e.button!==0)return; dragging=true; autoFit=false; sx=e.clientX;sy=e.clientY;ox=v.tx;oy=v.ty;stage.classList.add('grabbing'); e.preventDefault(); });
  document.addEventListener('mousemove', function(e){ if(!dragging)return; v.tx=ox+(e.clientX-sx); v.ty=oy+(e.clientY-sy); apply(); });
  document.addEventListener('mouseup', function(){ if(dragging){dragging=false;stage.classList.remove('grabbing');} });
  stage.addEventListener('dblclick', fit);
  // 浮层刚插进文档时 flex 还没算完，量到的高度可能是 0；补两拍再适应一次
  // rAF 在窗口不可见/无头环境里可能不触发，用 setTimeout 更稳；120ms 再补一次兜住布局延迟
  setTimeout(function(){
    doFit();
    setTimeout(function(){ if(autoFit) doFit(); }, 120);
  }, 0);
  if(window.ResizeObserver){
    ro = new ResizeObserver(function(){ if(autoFit) doFit(); });
    ro.observe(stage);
  }
}
function mmExport(card){
  if(!card.svg) return;
  // 优先序列化"屏幕上这一份"：图里的 KaTeX 公式是运行时插进 DOM 的 foreignObject，
  // 直接导 card.svg 源码会把公式导成降级文本。
  var live = card.wrap ? card.wrap.querySelector('.mm-canvas svg') : null;
  var svg;
  if(live){
    svg = live.cloneNode(true);
  }else{
    var tmp = document.createElement('div');
    tmp.innerHTML = card.svg;
    svg = tmp.firstElementChild;
  }
  if(!svg) return;
  // 有公式就把它依赖的样式表（含内嵌字体）一起写进文件，导出的 SVG 才能自带排版
  if(svg.querySelector('foreignObject.kxfig-fo')){
    var cssEl = document.getElementById('katex-css');
    if(cssEl && cssEl.textContent && !svg.querySelector('style.kx-css')){
      var st = document.createElementNS('http://www.w3.org/2000/svg', 'style');
      st.setAttribute('class', 'kx-css');
      st.textContent = cssEl.textContent;
      svg.insertBefore(st, svg.firstChild);
    }
  }
  svg.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
  var text = '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(svg);
  post({type:'mermaid_export', data:{svg:text, name: card.exportName || 'mermaid'}});
}

// ---------------- Python 绘图卡片 ----------------
// 与 mermaid 卡片同一套交互（缩放/平移/全屏/导出），区别是不需要渲染引擎：
// 后端执行 dsplot 直接产出 SVG，这里只负责上屏。
var PLOT = { cards: [] };

function plotCard(svg){
  var wrap = document.createElement('div');
  wrap.className = 'mm-wrap plot-wrap';
  wrap.innerHTML =
    '<div class="mm-head">'+
      '<span class="mm-tag">PYTHON 绘图</span>'+
      '<div class="mm-tools">'+
        '<button type="button" class="mm-tool" data-mm-act="zoomout" title="缩小">−</button>'+
        '<button type="button" class="mm-tool" data-mm-act="zoomfit" title="适应">适应</button>'+
        '<button type="button" class="mm-tool" data-mm-act="zoomin" title="放大">＋</button>'+
        '<button type="button" class="mm-tool" data-mm-act="full" title="全屏查看">⛶ 全屏</button>'+
        '<button type="button" class="mm-tool" data-mm-act="export" title="导出 SVG">导出 SVG</button>'+
      '</div>'+
    '</div>'+
    '<div class="mm-stage"><div class="mm-canvas"></div>'+
    '</div>';
  var card = {wrap:wrap, src:'', svg:svg, err:null, view:'chart', scale:1, tx:0, ty:0,
              label:'PYTHON 绘图', exportName:'plot'};
  wrap._mmCard = card;
  bindCardInteraction(card);
  PLOT.cards.push(card);
  return wrap;
}

// 图可以"随文穿插"：模型在正文里写 {{plot:1}}（或 [[plot:1]]），
// 第 1 张图就插在那句话后面；没被引用到的图按顺序排在回复末尾，不会丢。
var PLOT_TOKEN_RE = /\{\{\s*plot\s*[:：]?\s*(\d+)\s*\}\}|\[\[\s*plot\s*[:：]?\s*(\d+)\s*\]\]/gi;

function stripPlotTokens(s){
  return String(s == null ? '' : s).replace(PLOT_TOKEN_RE, '');
}

function placePlotCards(root, cards){
  var used = {};
  if(!cards.length) return used;
  var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  var nodes = [], n;
  while((n = walker.nextNode())){
    if(new RegExp(PLOT_TOKEN_RE.source, 'i').test(n.nodeValue || '')) nodes.push(n);
  }
  nodes.forEach(function(node){
    if(kxAncestorSkipped(node)) return;          // 代码块/公式里的不算
    var text = node.nodeValue || '';
    var re = new RegExp(PLOT_TOKEN_RE.source, 'gi');
    var pieces = [], last = 0, m;
    while((m = re.exec(text))){
      var idx = parseInt(m[1] || m[2], 10);
      var card = cards[idx - 1];
      if(!card || used[idx]) continue;
      used[idx] = true;
      if(m.index > last) pieces.push(text.slice(last, m.index));
      pieces.push(card);
      last = m.index + m[0].length;
    }
    if(!pieces.length) return;
    if(last < text.length) pieces.push(text.slice(last));

    var frag = document.createDocumentFragment(), anchors = [];
    pieces.forEach(function(piece){
      if(typeof piece === 'string'){ frag.appendChild(document.createTextNode(piece)); return; }
      var a = document.createElement('span');
      a.className = 'plot-anchor';
      a._card = piece.wrap || piece;   // cards 里存的是 card 对象，取它的 DOM 容器
      anchors.push(a);
      frag.appendChild(a);
    });
    if(!node.parentNode) return;
    node.parentNode.replaceChild(frag, node);

    // 卡片是块级元素，不能留在 <p> 里：挪到最近块级元素的后面
    anchors.forEach(function(a){
      var cardEl = a._card;
      var block = a.closest ? a.closest('p,li,h1,h2,h3,h4,blockquote,div') : null;
      if(!block || !block.parentNode){ a.remove(); return; }
      var only = (block.textContent || '').trim() === '';
      if(only && block.tagName === 'P'){
        block.parentNode.insertBefore(cardEl, block);
        block.remove();
      }else{
        block.parentNode.insertBefore(cardEl, block.nextSibling);
      }
      a.remove();
    });
  });
  return used;
}

function bindPlots(root, plots){
  if(!root || !plots || !plots.length) return;
  // 清掉上一轮重建后已经脱离文档的卡片，避免反复重建时越攒越多
  PLOT.cards = PLOT.cards.filter(function(c){ return c.wrap && c.wrap.isConnected; });
  var wraps = [];
  plots.forEach(function(svg){
    if(typeof svg !== 'string' || svg.indexOf('<svg') < 0) return;
    wraps.push(plotCard(svg));
  });
  if(!wraps.length) return;
  var cards = wraps.map(function(w){ return w._mmCard; });

  var used = placePlotCards(root, cards);
  var rest = [];
  cards.forEach(function(c, i){ if(!used[i + 1]) rest.push(c.wrap); });
  if(rest.length){
    var box = document.createElement('div');
    box.className = 'plot-list';
    rest.forEach(function(w){ box.appendChild(w); });
    root.appendChild(box);
  }

  // 等一拍再量尺寸：此刻节点可能还没进文档，clientWidth 为 0 会让"适应"算错
  function paintAll(tries){
    var pending = false;
    cards.forEach(function(c){
      if(!c.wrap.isConnected) return;
      if(!paintMermaid(c)) pending = true;
    });
    if(pending && (tries || 0) < 5) setTimeout(function(){ paintAll((tries || 0) + 1); }, 120);
  }
  setTimeout(function(){ paintAll(0); }, 30);
}

// ---------------- Viser 交互视图卡片 ----------------
// 与静态 SVG 图并行：同一个 URL 既能内嵌在聊天区，也能交给桌面端开独立窗口/系统浏览器。
var VISER = { cards: [] };
var VISER_TOKEN_RE = /\{\{\s*viser\s*[:：]?\s*(\d+)\s*\}\}|\[\[\s*viser\s*[:：]?\s*(\d+)\s*\]\]/gi;

function stripViserTokens(s){
  return String(s == null ? '' : s).replace(VISER_TOKEN_RE, '');
}

function viserCard(info, index){
  var url = String((info && info.url) || '');
  var cap = String((info && info.caption) || '');
  var code = String((info && info.code) || '');
  var chat = Array.isArray(info && info.chat) ? info.chat.slice() : [];
  var wrap = document.createElement('div');
  wrap.className = 'viser-wrap';
  wrap.innerHTML =
    '<div class="mm-head">'+
      '<button type="button" class="mm-tool" data-vis-act="large" title="大窗口查看">放大</button>'+
      '<button type="button" class="mm-tool" data-vis-act="browser" title="用系统浏览器打开">独立网页</button>'+
      '<button type="button" class="mm-tool" data-vis-act="edit" title="改这段代码，本地重新绘制">改代码</button>'+
    '</div>'+
    '<div class="viser-stage"><span>交互视图加载中…若未显示，请点右上角「内嵌窗口」或「独立网页」</span>'+
    '</div><div class="viser-cap"></div>';
  // iframe 用 DOM 创建：即使模板调整也不会因 querySelector 为 null 而炸掉整条助手消息
  var frame = document.createElement('iframe');
  frame.setAttribute('loading', 'lazy');
  frame.title = '交互几何视图';
  if(url) frame.src = url;
  var stage = wrap.querySelector('.viser-stage');
  if(stage) stage.appendChild(frame);
  var capEl = wrap.querySelector('.viser-cap');
  if(capEl){
    try{ capEl.innerHTML = markdown(cap, false); bindMath(capEl); }
    catch(e){ capEl.textContent = cap || ''; }
  }
  wrap.querySelectorAll('[data-vis-act]').forEach(function(btn){
    btn.addEventListener('click', function(){
      post({type:'viser_action', data:{act:btn.getAttribute('data-vis-act'), url:url, caption:cap,
        code:code, chat:chat, index:(index===undefined ? null : index)}});
    });
  });
  VISER.cards.push(wrap);
  return wrap;
}

function placeViserCards(root, cards){
  var used = {};
  if(!cards.length) return used;
  var walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT, null);
  var nodes = [], n;
  while((n = walker.nextNode())){
    if(new RegExp(VISER_TOKEN_RE.source, 'i').test(n.nodeValue || '')) nodes.push(n);
  }
  nodes.forEach(function(node){
    if(kxAncestorSkipped(node)) return;
    var text = node.nodeValue || '';
    var re = new RegExp(VISER_TOKEN_RE.source, 'gi');
    var pieces = [], last = 0, m;
    while((m = re.exec(text))){
      var idx = parseInt(m[1] || m[2], 10);
      var card = cards[idx - 1];
      if(!card || used[idx]) continue;
      used[idx] = true;
      if(m.index > last) pieces.push(text.slice(last, m.index));
      pieces.push(card);
      last = m.index + m[0].length;
    }
    if(!pieces.length) return;
    if(last < text.length) pieces.push(text.slice(last));
    var frag = document.createDocumentFragment(), anchors = [];
    pieces.forEach(function(piece){
      if(typeof piece === 'string'){ frag.appendChild(document.createTextNode(piece)); return; }
      var a = document.createElement('span');
      a.className = 'plot-anchor'; a._card = piece; anchors.push(a); frag.appendChild(a);
    });
    if(!node.parentNode) return;
    node.parentNode.replaceChild(frag, node);
    anchors.forEach(function(a){
      var block = a.closest ? a.closest('p,li,h1,h2,h3,h4,blockquote,div') : null;
      if(!block || !block.parentNode){ a.remove(); return; }
      if(!(block.textContent || '').trim() && block.tagName === 'P'){
        block.parentNode.insertBefore(a._card, block); block.remove();
      }else{
        block.parentNode.insertBefore(a._card, block.nextSibling);
      }
      a.remove();
    });
  });
  return used;
}

function bindVisers(root, visitors, index){
  if(!root || !visitors || !visitors.length) return;
  VISER.cards = VISER.cards.filter(function(w){ return w && w.isConnected; });
  var wraps = [];
  visitors.forEach(function(info){ if(info && info.url) wraps.push(viserCard(info, index)); });
  if(!wraps.length) return;
  var used = placeViserCards(root, wraps);
  var rest = [];
  wraps.forEach(function(w, i){ if(!used[i + 1]) rest.push(w); });
  if(rest.length){
    var box = document.createElement('div');
    box.className = 'viser-list';
    rest.forEach(function(w){ box.appendChild(w); });
    root.appendChild(box);
  }
}

// ---------------- Markdown ----------------
function esc(s){ return s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;').replace(/'/g,'&#39;'); }
// 链接 URL 白名单：仅 http/https/mailto 与相对路径/锚点；危险 scheme 返回 null（降级为纯文本）。
// 大小写不敏感、忽略首尾空白；URL 已经过 esc()，这里再兜一次属性转义，杜绝 href 属性注入。
function safeLinkUrl(raw){
  var u = String(raw == null ? '' : raw).trim();
  var scheme = u.match(/^([A-Za-z][A-Za-z0-9+.\-]*):/);
  if(scheme){
    var proto = scheme[1].toLowerCase();
    if(proto !== 'http' && proto !== 'https' && proto !== 'mailto') return null;
  } else if(u.charAt(0) !== '/' && u.charAt(0) !== '#'){
    return null;
  }
  return u.replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}
function inlineMd(s, allowBracketRefs){
  s = esc(s);
  // 行内码
  s = s.replace(/`([^`\n]+)`/g, '<code class="inline">$1</code>');
  // 链接：URL 先过白名单，危险 scheme 只显示文字不生成 <a>
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, function(_m, label, url){
    var href = safeLinkUrl(url);
    if(href === null) return label;
    return '<a href="' + href + '">' + label + '</a>';
  });
  // 加粗
  s = s.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  // 接口给的 annotations 带位置时，用 \u0001n\u0002 标记插入（见 injectRefs）
  s = s.replace(/\u0001(\d{1,2})\u0002/g, function(_m, n){
    return '<sup class="ref" data-n="'+n+'">'+n+'</sup>';
  });
  if(allowBracketRefs === false) return s;
  // 模型自己在正文里写的 [1] / [1,2] / [1-3] 也转成上标索引，
  // 行内代码、链接、以及 $...$ 公式里的方括号不处理
  // （$[1,3]$ 这种闭区间如果被当成引用角标，公式会被 <sup> 标签撑坏）
  var parts = s.split(/(<code[\s\S]*?<\/code>|<a\b[\s\S]*?<\/a>|\$[^$\n]{1,400}\$|\\\([\s\S]{1,400}?\\\))/g);
  for(var i=0;i<parts.length;i++){
    if(i % 2) continue;
    parts[i] = parts[i].replace(/\[(\d{1,2}(?:\s*[,，\-–]\s*\d{1,2})*)\]/g, function(_m, nums){
      var out = [];
      String(nums).split(/\s*[,，]\s*/).forEach(function(seg){
        var range = seg.split(/\s*[\-–]\s*/);
        if(range.length === 2){
          var a = parseInt(range[0],10), b = parseInt(range[1],10);
          for(var k=a; k<=b && k<=99; k++) out.push(k);
        } else if(seg){
          out.push(parseInt(seg,10));
        }
      });
      return out.filter(function(n){ return n >= 1; })
                .map(function(n){ return '<sup class="ref" data-n="'+n+'">'+n+'</sup>'; })
                .join('');
    });
    // 兜底：模型偶尔裸写 LaTeX（Π_{i=1}^{k+1}），没被 $...$ 包住就渲染不出来。
    // 只认"单词 + 花括号上下标"这个很明确的形状，避免误伤 system_prompt 这类写法。
    parts[i] = parts[i].replace(
      /([A-Za-z\u0391-\u03c9][A-Za-z0-9\u0391-\u03c9]*)((?:\^\{[^{}]{1,40}\}|_\{[^{}]{1,40}\}){1,3})/g,
      function(_m, base, scripts){ return '$' + base + scripts + '$'; }
    );
  }
  return parts.join('');
}

// 给上标索引挂上对应的来源：悬停看标题，点击直接打开
function bindRefs(root, d){
  var cites = (d && d.citations) || [];
  var srcs = (d && d.sources) || [];
  root.querySelectorAll('sup.ref').forEach(function(el){
    var n = parseInt(el.getAttribute('data-n'), 10);
    var cite = cites[n-1] || srcs[n-1];
    if(!cite || !cite.url){ el.className = 'ref plain'; return; }
    el.title = cite.title || cite.url;
    el.onclick = function(ev){ ev.stopPropagation(); post({type:'open_url', data:cite.url}); };
  });
}
// 把 annotations 的字符位置变成正文里的上标序号（官方那种"这句话用了搜索"）
function injectRefs(text, cites){
  var marks = {}, hit = false;
  (cites || []).forEach(function(c, i){
    var p = -1;
    if(c && typeof c.end_index === 'number') p = c.end_index;
    else if(c && typeof c.start_index === 'number') p = c.start_index;
    if(p < 0 || p > text.length) return;
    hit = true;
    (marks[p] = marks[p] || []).push(i + 1);
  });
  if(!hit) return {text: text, indexed: false};
  Object.keys(marks).map(Number).sort(function(a, b){ return b - a; }).forEach(function(p){
    var tag = marks[p].map(function(n){ return '\u0001' + n + '\u0002'; }).join('');
    text = text.slice(0, p) + tag + text.slice(p);
  });
  return {text: text, indexed: true};
}

function markdown(text, allowBracketRefs){
  if(!text) return '';
  var lines = text.replace(/\r\n/g,'\n').split('\n');
  var html = [], i = 0, listStack = [];
  function closeLists(){ while(listStack.length){ html.push('</'+listStack.pop()+'>'); } }
  function pushList(tag){ if(listStack.length && listStack[listStack.length-1]===tag) return; closeLists(); listStack.push(tag); html.push('<'+tag+'>'); }
  while(i < lines.length){
    var line = lines[i];
    var t = line.trim();
    // 代码块
    if(t.startsWith('```')){
      var lang = t.slice(3).trim();
      i++;
      var code = [];
      while(i < lines.length && !lines[i].trim().startsWith('```')){ code.push(lines[i]); i++; }
      var src = code.join('\n');
      i++;
      // Mermaid：只在启用且源码非空时出卡片；关闭/空内容回退为普通代码块
      if(MM.enabled && isMermaidLang(lang) && src.trim()){
        html.push(mermaidCardHtml(src));
      }else{
        html.push('<div class="code-head"><span>'+(esc(lang)||'code')+'</span><button class="copy-code">复制</button></div><pre><code>');
        html.push(highlight(src, lang));
        html.push('</code></pre>');
      }
      continue;
    }
    if(!t){
      closeLists(); html.push('');
      i++; continue;
    }
    // 块级公式：$$...$$ 或 \[...\]（放在代码块之后，代码里的 $$ 不受影响）
    if(t.startsWith('$$') || t.startsWith('\\[')){
      var op = t.startsWith('$$') ? '$$' : '\\[';
      var cl = t.startsWith('$$') ? '$$' : '\\]';
      var first = t.slice(op.length);
      var texLines = [];
      if(first.trim().length > cl.length && first.trim().endsWith(cl)){
        texLines.push(first.trim().slice(0, -cl.length));
        i++;
      }else{
        if(first.trim()) texLines.push(first);
        i++;
        while(i < lines.length && !lines[i].trim().endsWith(cl)){ texLines.push(lines[i]); i++; }
        if(i < lines.length){
          var tailLine = lines[i].trim();
          var inner = tailLine.slice(0, tailLine.length - cl.length);
          if(inner) texLines.push(inner);
          i++;
        }
      }
      closeLists();
      html.push(mathBlockHtml(texLines.join('\n')));
      continue;
    }
    // 标题
    var m = t.match(/^(#{1,6})\s+(.*)$/);
    if(m){ closeLists(); var lvl=m[1].length; if(lvl<=3) html.push('<h'+lvl+'>'+inlineMd(m[2], allowBracketRefs)+'</h'+lvl+'>'); else html.push('<p><strong>'+inlineMd(m[2], allowBracketRefs)+'</strong></p>'); i++; continue; }
    // 分隔线
    if(/^([-*_])\1{2,}$/.test(t)){ closeLists(); html.push('<hr>'); i++; continue; }
    // 引用
    var q = line.match(/^>\s?(.*)$/);
    if(q){ closeLists(); html.push('<blockquote>'+inlineMd(q[1], allowBracketRefs)+'</blockquote>'); i++; continue; }
    // 无序列表
    var ul = line.match(/^(\s*)[-*+]\s+(.*)$/);
    if(ul){ pushList('ul'); html.push('<li>'+inlineMd(ul[2], allowBracketRefs)+'</li>'); i++; continue; }
    // 有序列表
    var ol = line.match(/^(\s*)\d+[.)]\s+(.*)$/);
    if(ol){ pushList('ol'); html.push('<li>'+inlineMd(ol[2], allowBracketRefs)+'</li>'); i++; continue; }
    // 表格
    if(t.indexOf('|')>=0 && i+1<lines.length && /^\s*\|?[\s:|-]+\|?\s*$/.test(lines[i+1]) && lines[i+1].indexOf('-')>=0){
      closeLists();
      var head = t.split('|').map(function(c){return c.trim();}).filter(function(c){return c!=='';});
      i += 2;
      var rows = [];
      while(i<lines.length && lines[i].indexOf('|')>=0){ rows.push(lines[i]); i++; }
      html.push('<table><thead><tr>'+head.map(function(c){return '<th>'+inlineMd(c, allowBracketRefs)+'</th>';}).join('')+'</tr></thead><tbody>');
      rows.forEach(function(r){
        var cells = r.split('|').map(function(c){return c.trim();}).filter(function(c){return c!=='';});
        html.push('<tr>'+cells.map(function(c){return '<td>'+inlineMd(c, allowBracketRefs)+'</td>';}).join('')+'</tr>');
      });
      html.push('</tbody></table>');
      continue;
    }
    closeLists();
    html.push('<p>'+inlineMd(t, allowBracketRefs)+'</p>');
    i++;
  }
  closeLists();
  return html.join('\n');
}

// ---------------- 代码高亮（轻量） ----------------
var KEYWORDS = ['def','return','if','else','elif','for','while','import','from','class','try','except','finally','with','as','in','not','and','or','None','True','False','lambda','yield','pass','break','continue','global','nonlocal','raise','assert','print','self','function','var','let','const','new','this','null','undefined','true','false','async','await','switch','case','default','do','public','private','static','void','int','float','double','char','bool','string','goto','sizeof','typedef','struct','enum','union','include','define','using','namespace','template','echo','cd','ls','rm','cp','mv','mkdir','sudo','apt','pip','git','npm'];
function highlight(code, lang){
  var out = '';
  var re = /(\/\/[^\n]*|#[^\n]*|\/\*[\s\S]*?\*\/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|`(?:[^`\\]|\\.)*`|\b\d+(?:\.\d+)?\b|\b[A-Za-z_]\w*\b)/g;
  var last = 0, m;
  while((m = re.exec(code)) !== null){
    out += esc(code.slice(last, m.index));
    var tok = m[0];
    if(/^(\/\/|#|\/\*)/.test(tok)) out += '<span class="tok-com">'+esc(tok)+'</span>';
    else if(/^["'`]/.test(tok)) out += '<span class="tok-str">'+esc(tok)+'</span>';
    else if(/^\d/.test(tok)) out += '<span class="tok-num">'+esc(tok)+'</span>';
    else if(KEYWORDS.indexOf(tok)>=0) out += '<span class="tok-kw">'+esc(tok)+'</span>';
    else if(/^[A-Za-z_]/.test(tok) && /[A-Za-z_]\s*\(/.test(code.slice(m.index, m.index+tok.length+1))) out += '<span class="tok-fn">'+esc(tok)+'</span>';
    else out += esc(tok);
    last = m.index + tok.length;
  }
  out += esc(code.slice(last));
  return out.replace(/\u0001\d{1,2}\u0002/g, '');
}

// ---------------- 链接与代码复制 ----------------
function bindLinks(root){
  root.querySelectorAll('a[href]').forEach(function(a){
    a.onclick = function(ev){ ev.preventDefault(); post({type:'open_url', data:a.getAttribute('href')}); };
  });
}
function bindCodeCopy(root){
  root.querySelectorAll('.copy-code').forEach(function(btn){
    btn.onclick = function(){
      var code = btn.closest('div').nextElementSibling.querySelector('code');
      var text = code ? code.innerText : '';
      post({type:'copy', data:text});
      btn.textContent = '已复制';
      setTimeout(function(){ btn.textContent='复制'; }, 1200);
    };
  });
}

// ---------------- 选中文本：朗读 / 引用 ----------------
var selBar = null;
function hideSelBar(){
  if(selBar){ selBar.remove(); selBar = null; }
}
function msgText(el){
  if(!el) return '';
  var b = el.querySelector('.user-bubble, .asst-body');
  return b ? (b.innerText || '').trim() : '';
}
// 收集引用上下文：选中消息本身 + 前后各一条（只取角色与摘要，避免太长）
function quoteContext(el, picked){
  var ctx = [];
  var all = Array.prototype.slice.call(document.querySelectorAll('#spacer > .msg[data-role]'));
  var pos = all.indexOf(el);
  function brief(node){
    if(!node) return null;
    var role = node.getAttribute('data-role') === 'user' ? '用户' : '助手';
    var t = msgText(node).replace(/\s+/g, ' ').slice(0, 220);
    return t ? {role:role, text:t} : null;
  }
  var prev = pos > 0 ? brief(all[pos-1]) : null;
  var self = {role: el.getAttribute('data-role') === 'user' ? '用户' : '助手', text: msgText(el).slice(0, 1200)};
  var next = pos >= 0 && pos < all.length-1 ? brief(all[pos+1]) : null;
  if(prev) ctx.push(prev);
  ctx.push(self);
  if(next) ctx.push(next);
  // 顶层 role 直接取当前被引用消息（self）的角色，避免 Python 侧用 context[-1] 误取到「下一条」
  return {index: el.getAttribute('data-index'), picked: picked, role: self.role, context: ctx};
}
function showSelBar(rect, data){
  hideSelBar();
  selBar = document.createElement('div');
  selBar.className = 'sel-bar';
  selBar.innerHTML = '<button data-a="speak" title="朗读选中的文字">🔊 朗读</button>'+
                     '<button data-a="quote" title="引用这段文字继续提问">❝ 引用</button>';
  document.body.appendChild(selBar);
  var w = selBar.offsetWidth || 168;
  var left = Math.max(6, Math.min(rect.left + rect.width/2 - w/2, window.innerWidth - w - 6));
  var top = rect.top - 44;
  if(top < 6) top = rect.bottom + 8;
  selBar.style.left = left + 'px';
  selBar.style.top = top + 'px';
  // 防止按下按钮时选区被清掉
  selBar.addEventListener('mousedown', function(e){ e.preventDefault(); });
  selBar.onclick = function(e){
    var btn = e.target.closest('button[data-a]');
    if(!btn) return;
    var a = btn.getAttribute('data-a');
    if(a === 'speak') post({type:'speak_selection', data:{text:data.picked}});
    else post({type:'quote_selection', data:data});
    hideSelBar();
    try{ window.getSelection().removeAllRanges(); }catch(err){}
  };
}
document.addEventListener('mouseup', function(e){
  if(selBar && selBar.contains(e.target)) return;
  setTimeout(function(){
    var sel = window.getSelection();
    var picked = sel ? String(sel).trim() : '';
    if(!picked || !sel || !sel.rangeCount){ hideSelBar(); return; }
    var range = sel.getRangeAt(0);
    var node = range.commonAncestorContainer;
    var el = node && node.nodeType === 3 ? node.parentElement : node;
    var owner = el && el.closest ? el.closest('.msg[data-role]') : null;
    if(!owner){ hideSelBar(); return; }
    showSelBar(range.getBoundingClientRect(), quoteContext(owner, picked.slice(0, 2000)));
  }, 10);
});
document.addEventListener('mousedown', function(e){
  if(selBar && !selBar.contains(e.target)) hideSelBar();
});
document.addEventListener('keydown', function(e){ if(e.key === 'Escape') hideSelBar(); });
viewport.addEventListener('scroll', hideSelBar);

// ---------------- 初始化 ----------------
post({type:'web_ready'});
</script>
</body>
</html>
"""


CHAT_HTML = CHAT_HTML.replace("__AVATAR__", _data_uri("deepseek-whale.png", 48))


def _split_doc(doc: str):
    css = doc.split("<style>", 1)[1].split("</style>", 1)[0]
    body = doc.split("<body>", 1)[1].split("<script>", 1)[0]
    js = doc.split("<script>", 1)[1].split("</script>", 1)[0]
    return css, body, js


CHAT_CSS, CHAT_BODY, CHAT_JS = _split_doc(CHAT_HTML)

# 外壳版页面里由外壳统一分发消息，去掉聊天自己的 message 监听
CHAT_JS_BARE = CHAT_JS.replace(
    """window.chrome.webview.addEventListener('message', function(e){
  var msg;
  try{ msg = typeof e.data === 'string' ? JSON.parse(e.data) : e.data; }catch(err){ return; }
  handle(msg);
});
""",
    "",
).replace("post({type:'web_ready'});", "")
