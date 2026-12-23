"""设置页面的 HTML（WebView2 渲染）。

整体风格跟主界面一致；表单值由 ui/settings_web.py 用 init 消息灌入，
点保存/测试时把整份表单 postMessage 回 Python。
"""

from __future__ import annotations

SETTINGS_HTML = r"""<!DOCTYPE html>
<html>
<head>
<meta charset="utf-8">
<style>
:root{
  --bg:#ffffff; --surface:#ffffff; --surface-soft:#fafbfc; --card:#f5f6f8;
  --border:#e4e6ea; --border-soft:#eff0f3;
  --text:#1a1c1f; --text-soft:#5a6068; --text-dim:#9aa0aa;
  --accent:#4d6bfe; --accent-soft:#edf0ff; --danger:#e5484d; --ok:#1a7f37;
}
body.dark{
  --bg:#16181b; --surface:#1c1e22; --surface-soft:#202227; --card:#26282d;
  --border:#34373d; --border-soft:#2a2d32;
  --text:#e7e9ec; --text-soft:#a9afb8; --text-dim:#7c848e;
  --accent:#7c93ff; --accent-soft:#262c45; --danger:#f0716e; --ok:#4ade80;
}
*{box-sizing:border-box}
html{color-scheme:light}
html:has(body.dark){color-scheme:dark}   /* 让原生复选框/滚动条跟着深色走，不然会出现白方块 */
html,body{margin:0;padding:0;height:100%;overflow:hidden;background:var(--bg)}
body{font-family:"Microsoft YaHei UI","Microsoft YaHei","Segoe UI",Arial,sans-serif;font-size:13.5px;color:var(--text)}
#app{display:flex;flex-direction:column;height:100%}
#head{padding:18px 24px 10px;flex-shrink:0}
#head h1{margin:0;font-size:19px}
#head p{margin:4px 0 0;font-size:12px;color:var(--text-dim)}
#form{flex:1;overflow-y:auto;padding:0 24px 12px}
#form::-webkit-scrollbar{width:10px}
#form::-webkit-scrollbar-thumb{background:var(--border);border-radius:5px}

/* ---------- 版式：内容居中、区块用发丝线分隔 ---------- */
#head{padding:20px max(24px, calc((100% - 780px) / 2)) 6px}
#head h1{margin:0;font-size:18px;letter-spacing:.2px}
#head p{margin:5px 0 0;font-size:12px;color:var(--text-dim)}
#form{padding:6px max(24px, calc((100% - 780px) / 2)) 26px}

/* 区块标题：深色粗体 + 左侧小竖条，比原来的彩色小字更像"分组" */
.sec{
  display:flex;align-items:center;gap:8px;
  margin:22px 0 6px;padding-top:18px;border-top:1px solid var(--border-soft);
  font-size:13.5px;font-weight:600;color:var(--text);letter-spacing:.2px;
}
.sec::before{content:"";width:3px;height:12px;border-radius:2px;background:var(--accent);opacity:.75}
.sec:first-of-type{border-top:none;padding-top:4px;margin-top:6px}

/* 行：名字深、说明浅；hover 时整行浮起，扫读时不容易串行 */
.row{
  display:grid;grid-template-columns:112px minmax(0,1fr);gap:4px 14px;
  align-items:center;padding:7px 10px;margin:0 -10px 2px;border-radius:9px;
  transition:background .12s ease;
}
.row:hover{background:var(--surface-soft)}
.row > label.k{color:var(--text);font-size:13px;font-weight:500;line-height:1.5}
.row .ctl{min-width:0;display:flex;align-items:center;gap:8px}

input[type=text],input[type=password],input[type=number],select,textarea{
  width:100%;border:1px solid var(--border);background:var(--surface);color:var(--text);
  border-radius:9px;padding:7px 10px;font-size:13px;font-family:inherit;outline:none;
  transition:border-color .15s,box-shadow .15s;
}
input[type=text],input[type=password],input[type=number],select{height:34px}
input:hover,select:hover,textarea:hover{border-color:#d3d7de}
input:focus,select:focus,textarea:focus{border-color:var(--accent);box-shadow:0 0 0 3px var(--accent-soft)}
input:disabled,select:disabled{opacity:.55;cursor:not-allowed}
textarea{resize:vertical;line-height:1.65}

/* 说明文字对齐到控件列，读起来是一条竖线 */
.hint{
  font-size:11.5px;color:var(--text-dim);line-height:1.65;
  margin:-1px 0 6px 126px;max-width:640px;
}
.sw{display:flex;align-items:center;gap:8px;cursor:pointer;user-select:none;color:var(--text-soft);font-size:13px;line-height:1.5}
.sw:hover{color:var(--text)}
.sw input{width:15px;height:15px;margin:0;accent-color:var(--accent);cursor:pointer;flex-shrink:0}
.small{width:120px !important;flex-shrink:0}
.btn{height:32px;padding:0 14px;border-radius:9px;border:1px solid var(--border);background:var(--surface);color:var(--text-soft);font-size:12.5px;cursor:pointer;transition:background .15s,color .15s,border-color .15s}
.btn:hover{background:var(--surface-soft);color:var(--text);border-color:#d3d7de}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff;font-weight:600}
.btn.primary:hover{filter:brightness(1.06);color:#fff}
.btn.solid{background:var(--text);border-color:var(--text);color:var(--bg);font-weight:600}
.btn.solid:hover{filter:brightness(1.15)}
.btn:disabled{opacity:.45;cursor:not-allowed}
#foot{
  flex-shrink:0;display:flex;align-items:center;gap:10px;
  padding:12px max(24px, calc((100% - 780px) / 2));
  border-top:1px solid var(--border-soft);background:var(--surface);
}
#test{font-size:12px;color:var(--text-dim);flex:1;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#test.ok{color:var(--ok)} #test.bad{color:var(--danger)}
.dir{font-size:11.5px;color:var(--text-dim);word-break:break-all}
.upd-card{border:1px solid var(--border);border-radius:12px;padding:14px 16px;background:var(--surface-soft);margin:2px 0 10px}
/* ---------- 阅读排版 ---------- */
.typo-grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px 30px;margin:2px 0 10px 126px}
.typo-item{display:flex;align-items:center;gap:8px;min-width:0}
.typo-item .k2{width:70px;flex-shrink:0;font-size:12px;color:var(--text-soft)}
.typo-item input[type=range]{flex:1;min-width:0;accent-color:var(--accent);height:18px}
.typo-item .v{width:48px;flex-shrink:0;text-align:right;font-size:12px;color:var(--text-dim);font-variant-numeric:tabular-nums}
.typo-preview{border:1px solid var(--border);border-radius:12px;background:var(--surface);padding:16px var(--tp-pad,36px);margin:0 0 10px;
  font-size:var(--tp-fs,16px);line-height:var(--tp-lh,1.85);font-family:var(--tp-font,inherit);color:var(--text);

  max-height:190px;overflow:auto}
.typo-preview h4{margin:0 0 .5em;font-size:1.12em}
.typo-preview p{margin:var(--tp-para,.55em) 0}
.typo-preview ul{margin:var(--tp-para,.55em) 0;padding-left:1.5em}
.typo-preview code{background:var(--card);border-radius:4px;padding:1px 5px;font-size:.88em}
.typo-preview .tp-note{font-size:11px;color:var(--text-dim)}
.typo-bar{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:0 0 10px 126px}
.typo-bar .btn{height:28px;padding:0 11px;font-size:12px}
.upd-top{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:12.5px;color:var(--text-soft)}
.upd-top b{color:var(--text);font-weight:600}
.upd-msg{margin:10px 0 12px;font-size:13px;color:var(--text);line-height:1.5}
.upd-msg.ok{color:var(--ok)} .upd-msg.bad{color:var(--danger)}
.upd-msg.new{color:var(--accent);font-weight:700}
.upd-msg.pre{color:var(--text-soft)}
.upd-tag{display:inline-block;margin-left:6px;padding:1px 6px;border-radius:5px;background:var(--accent-soft);color:var(--accent);font-size:11px;font-weight:600;vertical-align:middle}
.upd-btns{display:flex;gap:8px;flex-wrap:wrap}
.upd-notes{display:none;margin-top:12px;padding:10px 12px;border:1px solid var(--border-soft);border-radius:8px;background:var(--surface);font-size:12px;line-height:1.7;white-space:pre-wrap;word-break:break-word;max-height:190px;overflow:auto;color:var(--text-soft)}
.upd-notes.show{display:block}
</style>
</head>
<body>
<div id="app">
  <div id="head">
    <h1>设置</h1>
    <p>改完点「保存」生效；带 * 的项需要重启后完全生效。</p>
  </div>
  <div id="form">
    <div class="sec">账户</div>
    <div class="row"><label class="k">API Key</label><div class="ctl">
      <input type="password" id="api_key" placeholder="sk-...">
      <button class="btn" id="btn-test" style="flex-shrink:0">测试连接</button>
    </div></div>
    <div class="row"><label class="k">接口地址</label><div class="ctl"><input type="text" id="base_url" disabled></div></div>

    <div class="sec">外观</div>
    <div class="row"><label class="k">主题</label><div class="ctl">
      <select id="theme"><option value="light">浅色</option><option value="dark">深色</option></select>
    </div></div>

    <div class="sec">阅读排版</div>
    <div class="typo-grid">
      <div class="typo-item"><span class="k2">左右留白</span><input type="range" id="chat_pad_x" min="8" max="120" step="2"><span class="v" id="v_pad_x">36 px</span></div>
      <div class="typo-item"><span class="k2">行间距</span><input type="range" id="chat_line_height" min="1.2" max="2.6" step="0.05"><span class="v" id="v_lh">1.85</span></div>
      <div class="typo-item"><span class="k2">正文字号</span><input type="range" id="chat_font_size" min="12" max="24" step="1"><span class="v" id="v_fs">16 px</span></div>
      <div class="typo-item"><span class="k2">字体</span><select id="chat_font_family" style="flex:1"></select></div>
    </div>
    <div class="typo-bar">
      <button class="btn" id="btn-typo-reset">恢复默认</button>
    </div>
    <div class="typo-preview" id="typo_preview">
      <h4>💎 长文阅读示例</h4>
      <p>对话内容以 <b>本地 JSON</b> 保存，不上传第三方；适合需要长期交流、反复打磨的创作场景。</p>
      <ul><li>段落之间留有呼吸感，行距更舒展</li><li>支持 <code>system_prompt</code> 与停止词等精细参数</li></ul>
      <p class="tp-note">预览区实时反映上方设置，保存后应用到对话页。</p>
    </div>
    <div class="hint">字号、行距、字体只影响对话消息区；侧栏、输入栏保持原尺寸。</div>

    <div class="sec">生成参数</div>
    <div class="row"><label class="k">temperature</label><div class="ctl">
      <input type="number" id="temperature" step="0.1" min="0" max="2" class="small">
      <span class="hint2" id="temp-note" style="font-size:11.5px;color:var(--text-dim)"></span>
    </div></div>
    <div class="hint">0 ~ 2，越大越发散。开启深度思考时该参数不生效，会被忽略。</div>
    <div class="row"><label class="k">top_p</label><div class="ctl"><input type="number" id="top_p" step="0.05" min="0.01" max="1" class="small"></div></div>
    <div class="hint">核采样阈值。deepseek-flash 在思考模式下最低 0.95，低于 0.95 会按 0.95 发送。</div>
    <div class="row"><label class="k">最大输出</label><div class="ctl">
      <input type="number" id="max_tokens" step="256" min="0" class="small">
      <span style="font-size:11.5px;color:var(--text-dim)">tokens，0 = 服务端默认</span>
    </div></div>
    <div class="row" style="align-items:flex-start"><label class="k" style="padding-top:6px">系统提示词</label><div class="ctl">
      <textarea id="system_prompt" rows="4" placeholder="留空则使用内置提示词"></textarea>
    </div></div>
    <div class="row" style="align-items:flex-start"><label class="k" style="padding-top:6px">停止词</label><div class="ctl">
      <textarea id="stop_words" rows="3" placeholder="一行一个，最多 16 个"></textarea>
    </div></div>

    <div class="sec">默认开关</div>
    <div class="row"><label class="k">Mermaid 图表</label><div class="ctl"><label class="sw"><input type="checkbox" id="mermaid_enabled"> 渲染对话里的 mermaid 代码块（默认开启）</label></div></div>
    <div class="hint" style="margin-top:-6px">启用后 ```mermaid 代码块会显示可交互图表，可在图表/代码间切换；关闭则始终显示源码。</div>
    <div class="row"><label class="k">Python 绘图</label><div class="ctl"><label class="sw"><input type="checkbox" id="py_plot_enabled"> 允许模型调用 python_plot 画静态精确图（默认开启）</label></div></div>
    <div class="row"><label class="k">交互几何</label><div class="ctl"><label class="sw"><input type="checkbox" id="viser_enabled"> python_viser 交互视图；也可点输入栏「交互演示」开启，不点则不开放</label></div></div>
    <div class="hint" style="margin-top:-6px">开启后模型可以执行受限的 Python 绘图代码（已禁用文件、网络和系统调用，单次最长 12 秒），函数图像和几何图比 mermaid 精确；关闭则模型只能用文字和 mermaid 回答。</div>
    <div class="row"><label class="k">ModLens 识图</label><div class="ctl"><label class="sw"><input type="checkbox" id="modlens_enabled"> 纯文本模型粘贴图片时启用视觉桥接（默认开启）</label></div></div>
    <div class="row"><label class="k">强制 ModLens</label><div class="ctl"><label class="sw"><input type="checkbox" id="modlens_force"> 所有模型都走 ModLens 解析图片，覆盖原生识图通道</label></div></div>
    <div class="hint" style="margin-top:-6px">关闭强制后：deepseek-flash 等原生视觉模型直接传图；deepseek-v4-pro 等纯文本模型自动用 ModLens 把图片转成结构化证据再送入对话。</div>
    <div class="row"><label class="k">视觉后端</label><div class="ctl">
      <select id="modlens_backend"><option value="deepseek">DeepSeek 原生视觉（复用当前 API Key）</option><option value="openai">OpenAI 兼容视觉端点（自定义）</option></select>
    </div></div>
    <div id="modlens_openai_box" style="display:none">
      <div class="row"><label class="k">接口地址</label><div class="ctl"><input type="text" id="modlens_openai_base_url" placeholder="https://dashscope.aliyuncs.com/compatible-mode/v1"></div></div>
      <div class="row"><label class="k">API Key</label><div class="ctl"><input type="password" id="modlens_openai_api_key" placeholder="视觉端点的 Key"></div></div>
      <div class="row"><label class="k">视觉模型</label><div class="ctl"><input type="text" id="modlens_openai_model" placeholder="qwen3-vl-plus"></div></div>
      <div class="hint" style="margin-top:-6px">任何兼容 OpenAI 视觉协议的端点均可（qwen-vl / GLM-4V / SiliconFlow / OpenRouter 等）。留空则不配置，自动只用 DeepSeek 引擎。</div>
    </div>
    <div class="row"><label class="k">深度思考</label><div class="ctl"><label class="sw"><input type="checkbox" id="thinking"> 默认开启</label></div></div>
    <div class="row"><label class="k">联网搜索</label><div class="ctl"><label class="sw"><input type="checkbox" id="web_search"> 默认开启</label></div></div>
    <div class="row"><label class="k">读取链接</label><div class="ctl"><label class="sw"><input type="checkbox" id="read_url"> 自动读取消息里的网页链接</label></div></div>
    <div class="row"><label class="k">思考过程</label><div class="ctl"><label class="sw"><input type="checkbox" id="show_reasoning"> 界面显示思考过程</label></div></div>
    <div class="row"><label class="k">本地历史</label><div class="ctl"><label class="sw"><input type="checkbox" id="save_history"> 自动保存对话历史</label></div></div>
    <div class="row"><label class="k">文件解析</label><div class="ctl"><label class="sw"><input type="checkbox" id="rich"> 默认按「含图表识别」解析</label></div></div>

    <div class="sec">语音</div>
    <div class="row"><label class="k">朗读音色</label><div class="ctl"><select id="voice"></select></div></div>
    <div class="row"><label class="k">自动朗读</label><div class="ctl"><label class="sw"><input type="checkbox" id="auto_read"> 新回答生成完自动朗读</label></div></div>

    <div class="sec">网络</div>
    <div class="row"><label class="k">代理</label><div class="ctl"><input type="text" id="proxy" placeholder="http://127.0.0.1:7890，留空走系统代理"></div></div>
    <div class="row"><label class="k">超时</label><div class="ctl"><input type="number" id="timeout" step="10" min="10" class="small"><span style="font-size:11.5px;color:var(--text-dim)">秒</span></div></div>
    <div class="row"><label class="k">数据目录</label><div class="ctl"><span class="dir" id="data_dir"></span></div></div>

    <div class="sec">软件更新</div>
    <div class="upd-card">
      <div class="upd-top">
        <span>当前版本：<b id="upd-cur">—</b></span>
        <span>可用版本：<b id="upd-lat">—</b></span>
      </div>
      <div class="upd-msg" id="upd-msg">点「检查更新」查看是否有新版本。</div>
      <div class="upd-btns">
        <button class="btn" id="btn-check">检查更新</button>
        <button class="btn solid" id="btn-download" disabled>下载更新</button>
        <button class="btn" id="btn-changelog" disabled>查看更新日志</button>
      </div>
      <div class="upd-notes" id="upd-notes"></div>
    </div>
    <div class="row"><label class="k">更新源</label><div class="ctl"><input type="text" id="update_repo" placeholder="owner/repo，留空使用默认仓库"></div></div>
    <div class="hint">仅点「检查更新」时向 GitHub 发起一次匿名请求，不发送 API Key、对话或任何本地数据；不自动检查、不上报。</div>
  </div>
  <div id="foot">
    <span id="test"></span>
    <button class="btn" id="btn-cancel">取消</button>
    <button class="btn primary" id="btn-save">保存</button>
  </div>
</div>
<script>
"use strict";
var D = {};
function $(id){ return document.getElementById(id); }
function post(o){ try{ window.chrome.webview.postMessage(o); }catch(e){} }

window.chrome.webview.addEventListener('message', function(e){
  var msg;
  try{ msg = typeof e.data === 'string' ? JSON.parse(e.data) : e.data; }catch(err){ return; }
  if(!msg || !msg.type) return;
  if(msg.type === 'init') fill(msg.data || {});
  else if(msg.type === 'testing'){ $('btn-test').disabled = !!msg.data; $('test').textContent = msg.data ? '正在连接…' : $('test').textContent; }
  else if(msg.type === 'test_result'){
    var d = msg.data || {};
    $('test').textContent = d.text || '';
    $('test').className = d.ok ? 'ok' : 'bad';
  }
  else if(msg.type === 'upd_status') updChecking(!!msg.data);
  else if(msg.type === 'upd_result') renderUpd(msg.data || {});
});

function fill(d){
  D = d;
  D.font_css = d.font_css || {};
  document.body.classList.toggle('dark', !!d.dark);
  $('api_key').value = d.api_key || '';
  $('base_url').value = d.base_url || '';
  $('theme').value = d.theme || 'light';
  $('temperature').value = d.temperature;
  $('top_p').value = d.top_p;
  $('max_tokens').value = d.max_tokens || 0;
  $('system_prompt').value = d.system_prompt || '';
  $('stop_words').value = d.stop_words || '';
  $('proxy').value = d.proxy || '';
  $('timeout').value = d.timeout || 120;
  $('data_dir').textContent = d.data_dir || '';
  ['mermaid_enabled','py_plot_enabled','viser_enabled','modlens_enabled','modlens_force','thinking','web_search','read_url','show_reasoning','save_history','rich','auto_read'].forEach(function(k){
    // mermaid_enabled / py_plot_enabled / modlens_enabled 缺省（旧配置）时默认开启
    $(k).checked = (k === 'mermaid_enabled' || k === 'py_plot_enabled' || k === 'modlens_enabled') ? (d[k] !== false) : !!d[k];
  });
  $('modlens_backend').value = d.modlens_backend || 'deepseek';
  $('modlens_openai_base_url').value = d.modlens_openai_base_url || '';
  $('modlens_openai_api_key').value = d.modlens_openai_api_key || '';
  $('modlens_openai_model').value = d.modlens_openai_model || '';
  syncModlensBackend();
  var voice = $('voice'); voice.innerHTML = '';
  Object.keys(d.voices || {}).forEach(function(k){
    var o = document.createElement('option'); o.value = k; o.textContent = d.voices[k]; voice.appendChild(o);
  });
  voice.value = d.voice || 'stella';
  $('upd-cur').textContent = d.version || '—';
  $('upd-lat').textContent = d.latest_version || '—';
  $('update_repo').value = d.update_repo || d.repo_default || '';
  // 阅读排版
  var sel = $('chat_font_family'); sel.innerHTML = '';
  (d.font_presets || []).forEach(function(p){
    var o = document.createElement('option'); o.value = p.value; o.textContent = p.label; sel.appendChild(o);
  });
  $('chat_pad_x').value = d.chat_pad_x != null ? d.chat_pad_x : 36;
  $('chat_line_height').value = d.chat_line_height != null ? d.chat_line_height : 1.85;
  $('chat_font_size').value = d.chat_font_size != null ? d.chat_font_size : 16;
  var fam = d.chat_font_family || '';
  // 历史上存过 "custom"（自定义字体已下线）：下拉里没有这项就回落到系统默认
  if(!sel.querySelector('option[value="' + fam.replace(/"/g,'') + '"]')) fam = '';
  sel.value = fam;
  applyTypoPreview();
  syncTemp();
}

// ---------------- 阅读排版实时预览 ----------------
function typoValues(){
  return {
    pad_x: Number($('chat_pad_x').value),
    lh: Number($('chat_line_height').value),
    fs: Number($('chat_font_size').value),
    fam: $('chat_font_family').value
  };
}
function applyTypoPreview(){
  var v = typoValues();
  $('v_pad_x').textContent = v.pad_x + ' px';
  $('v_lh').textContent = v.lh.toFixed(2);
  $('v_fs').textContent = v.fs + ' px';
  var box = $('typo_preview'), s = box.style;
  s.setProperty('--tp-pad', v.pad_x + 'px');
  s.setProperty('--tp-lh', String(v.lh));
  s.setProperty('--tp-fs', v.fs + 'px');
  s.setProperty('--tp-para', Math.min(0.95, Math.max(0.35, 0.35 + (v.lh - 1.4) * 0.45)).toFixed(2) + 'em');
  var fam = (D.font_css && D.font_css[v.fam]) || '';
  if(fam) s.setProperty('--tp-font', fam); else s.removeProperty('--tp-font');
}
['chat_pad_x','chat_line_height','chat_font_size','chat_font_family'].forEach(function(id){
  $(id).addEventListener('input', applyTypoPreview);
  $(id).addEventListener('change', applyTypoPreview);
});

function syncTemp(){
  var think = $('thinking').checked;
  $('temperature').disabled = think;
  $('temp-note').textContent = think ? '思考模式下不生效' : '';
}
function syncModlensBackend(){
  var isOpenai = $('modlens_backend').value === 'openai';
  $('modlens_openai_box').style.display = isOpenai ? '' : 'none';
}
$('modlens_backend').addEventListener('change', syncModlensBackend);

function updChecking(on){
  $('btn-check').disabled = !!on;
  $('btn-check').textContent = on ? '检查中…' : '检查更新';
  if(on){
    $('upd-msg').className = 'upd-msg';
    $('upd-msg').textContent = '正在检查更新…';
    $('upd-notes').classList.remove('show');
  }
}

function renderUpd(d){
  D.upd = d;
  $('upd-cur').textContent = d.current || D.version || '—';
  var lat = $('upd-lat');
  // 用 textContent 拼接，避免把线上 tag 当 HTML 注入
  lat.textContent = d.latest || '—';
  if(d.latest){ lat.textContent = ''; lat.appendChild(document.createTextNode(d.latest)); }
  if(d.prerelease && d.latest){
    var tag = document.createElement('span'); tag.className='upd-tag'; tag.textContent='预发布';
    lat.appendChild(tag);
  }
  var m = $('upd-msg');
  m.textContent = d.message || '';
  m.className = 'upd-msg' + (!d.ok ? ' bad' : (d.has_update ? ' new' : (d.prerelease ? ' pre' : ' ok')));
  $('btn-download').disabled = !(d.ok && d.has_update && (d.download_url || d.html_url));
  $('btn-changelog').disabled = !(d.ok && (d.notes || d.html_url));
  $('upd-notes').textContent = d.notes || '';
  $('upd-notes').classList.remove('show');
}

function collect(){
  return {
    api_key: $('api_key').value,
    base_url: $('base_url').value,
    theme: $('theme').value,
    mermaid_enabled: $('mermaid_enabled').checked,
    py_plot_enabled: $('py_plot_enabled').checked,
    viser_enabled: $('viser_enabled').checked,
    modlens_enabled: $('modlens_enabled').checked,
    modlens_force: $('modlens_force').checked,
    modlens_backend: $('modlens_backend').value,
    modlens_openai_base_url: $('modlens_openai_base_url').value,
    modlens_openai_api_key: $('modlens_openai_api_key').value,
    modlens_openai_model: $('modlens_openai_model').value,
    thinking: $('thinking').checked,
    web_search: $('web_search').checked,
    read_url: $('read_url').checked,
    show_reasoning: $('show_reasoning').checked,
    save_history: $('save_history').checked,
    rich: $('rich').checked,
    auto_read: $('auto_read').checked,
    voice: $('voice').value,
    temperature: $('temperature').value,
    top_p: $('top_p').value,
    max_tokens: $('max_tokens').value,
    system_prompt: $('system_prompt').value,
    stop_words: $('stop_words').value,
    proxy: $('proxy').value,
    timeout: $('timeout').value,
    update_repo: $('update_repo').value,
    chat_pad_x: Number($('chat_pad_x').value),
    chat_line_height: Number($('chat_line_height').value),
    chat_font_size: Number($('chat_font_size').value),
    chat_font_family: $('chat_font_family').value,
    effort: D.effort
  };
}

$('thinking').addEventListener('change', syncTemp);
$('theme').addEventListener('change', function(){
  document.body.classList.toggle('dark', this.value === 'dark');
});
$('btn-save').onclick = function(){ post({type:'save', data: collect()}); };
$('btn-cancel').onclick = function(){ post({type:'close'}); };
$('btn-test').onclick = function(){ $('test').className = ''; post({type:'test', data: collect()}); };
$('btn-check').onclick = function(){ post({type:'check_update', data:{repo: $('update_repo').value}}); };
$('btn-typo-reset').onclick = function(){
  $('chat_pad_x').value = 36; $('chat_line_height').value = 1.85; $('chat_font_size').value = 16;
  $('chat_font_family').value = ''; applyTypoPreview();
};
$('btn-download').onclick = function(){ if(!this.disabled) post({type:'download_update'}); };
$('btn-changelog').onclick = function(){
  if(this.disabled) return;
  var box = $('upd-notes');
  if((D.upd && D.upd.notes) || box.textContent){ box.classList.toggle('show'); }
  else { post({type:'open_release'}); }
};
document.addEventListener('keydown', function(e){
  if(e.key === 'Escape') post({type:'close'});
  if((e.ctrlKey || e.metaKey) && e.key === 's'){ e.preventDefault(); $('btn-save').click(); }
});
post({type:'ready'});
</script>
</body>
</html>
"""


def settings_html() -> str:
    """返回设置页 HTML（留成函数，方便以后按主题/语言替换）。"""
    return SETTINGS_HTML
