"""交互图的增强预览页：Viser iframe + 改代码 + 「助手」对话。

Viser 自己的页面只管 3D 交互，工具栏那一套（Share / Scene tree）既英文又用不上。
放大窗口和系统浏览器都打开这个本地桥接页：它把 Viser 塞进 iframe，外面加一层
干净的「改代码」入口；助手对话走应用里已配置好的 API，Key 不进浏览器。
"""

from __future__ import annotations

import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Callable
from urllib.parse import urlparse

from dskit.viser_html import _asset as _katex_asset

_PAGE = r"""<!DOCTYPE html>
<html><head><meta charset="utf-8"><title>交互几何视图</title>
<style>
*{box-sizing:border-box}
html,body{margin:0;height:100%;font:14px/1.5 system-ui,-apple-system,"Microsoft YaHei",sans-serif;color:#1f2329;background:#f6f7f9}
#bar{height:44px;display:flex;align-items:center;gap:10px;padding:0 14px;background:#fff;border-bottom:1px solid #e5e8ec}
#bar b{font-size:14px;font-weight:600;flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
button{border:1px solid #d6dbe3;background:#fff;color:#3c4350;border-radius:7px;padding:6px 13px;font-size:13px;cursor:pointer}
button:hover{border-color:#4d6bfe;color:#4d6bfe}
button.primary{background:#4d6bfe;border-color:#4d6bfe;color:#fff}
button.primary:hover{color:#fff}
button:disabled{opacity:.6;cursor:default}
#stage{position:absolute;left:0;right:0;top:44px;bottom:0}
iframe{width:100%;height:100%;border:0;background:#fff}
.mask{position:fixed;inset:0;background:rgba(15,20,30,.45);display:none;align-items:center;justify-content:center;z-index:9;padding:20px}
.mask.on{display:flex}
.dlg{width:min(820px,94vw);max-height:90vh;background:#fff;border-radius:14px;box-shadow:0 18px 60px rgba(0,0,0,.22);display:flex;flex-direction:column;overflow:hidden}
.dlg h3{margin:0;padding:11px 12px 11px 18px;font-size:15px;font-weight:600;border-bottom:1px solid #eef0f3;display:flex;align-items:center;justify-content:space-between;gap:10px}
.close{border:none;background:transparent;font-size:21px;line-height:1;color:#7a8494;width:28px;height:28px;border-radius:6px;cursor:pointer;padding:0;flex-shrink:0}
.close:hover{background:#f1f3f6;color:#1f2329}
.body{padding:16px 18px;overflow:auto}
label{display:block;font-size:12px;color:#7a8494;margin-bottom:5px}
.field{margin-bottom:13px}
input,textarea{width:100%;box-sizing:border-box;border:1px solid #d6dbe3;border-radius:8px;padding:8px 10px;font:13px/1.55 inherit;color:#1f2329;outline:none;background:#fff}
input:focus,textarea:focus{border-color:#4d6bfe}
textarea.code{min-height:180px;font-family:Consolas,"Cascadia Mono",monospace;font-size:12.5px;white-space:pre;tab-size:4}
.ai-box{border-top:1px solid #eef0f3;padding-top:12px;margin-top:4px}
.ai-head{display:flex;align-items:center;gap:10px;font-size:12.5px;font-weight:600;color:#3c4350;margin-bottom:7px;min-height:26px}
.ai-log{max-height:132px;overflow:auto;border:1px solid #e5e8ec;border-radius:8px;background:#f8f9fb;padding:9px;margin-bottom:8px}
.ai-msg{margin:0 0 9px;font-size:12.5px;line-height:1.6;white-space:pre-wrap;word-break:break-word}
.ai-msg:last-child{margin-bottom:0}
.ai-msg .who{display:block;font-size:11px;color:#7a8494;margin-bottom:3px}
.ai-msg.user{background:#eef1ff;border-radius:8px;padding:7px 9px}
.ai-msg.err{color:#d2433a}
.ai-msg img{max-width:100%;max-height:100px;border-radius:6px;display:block;margin:5px 0}
.apply{border:1px solid #4d6bfe;background:#fff;color:#4d6bfe;border-radius:6px;padding:4px 10px;font-size:12px;cursor:pointer;margin-top:6px}
.apply:hover{background:#eef1ff}
.thumbs{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:7px}
.thumbs:empty{display:none}
.thumb{position:relative;width:52px;height:52px;border-radius:6px;overflow:hidden;border:1px solid #d6dbe3}
.thumb img{width:100%;height:100%;object-fit:cover}
.thumb button{position:absolute;top:0;right:0;border:none;border-radius:0;background:rgba(0,0,0,.55);color:#fff;width:16px;height:16px;line-height:14px;font-size:12px;cursor:pointer;padding:0}
.compose{display:flex;gap:7px;align-items:flex-end}
.compose textarea{flex:1;min-height:44px;max-height:110px;resize:vertical;margin:0}
.compose button{height:36px;white-space:nowrap;padding:0 13px}
.ai-status{font-size:12px;color:#7a8494;margin-top:6px;min-height:16px}
.ai-head .ai-actions{margin-left:auto;display:flex;gap:6px;font-weight:400}
.ai-head .ai-actions:empty{display:none}
.katex{font-size:1.02em}
.status{font-size:12px;color:#7a8494;flex:1}
.actions{display:flex;gap:8px;justify-content:flex-end;padding:10px 18px;border-top:1px solid #eef0f3}
__KATEX_CSS__
</style>__KATEX_JS__
</head><body>
<div id="bar"><b>交互几何视图</b><button id="edit">改代码</button></div>
<div id="stage"><iframe id="frame" title="交互几何视图"></iframe></div>
<div class="mask" id="mask"><div class="dlg">
<h3><span>改代码 · 本地重绘</span><button class="close" id="close" title="关闭" aria-label="关闭">×</button></h3>
<div class="body">
<div class="field"><label>图注（支持 $...$）</label><input id="cap"></div>
<div class="field"><label>生成的代码</label><textarea id="code" class="code" spellcheck="false"></textarea></div>
<div class="ai-box"><div class="ai-head">助手<span class="ai-actions" id="ai-actions"></span></div>
<div class="ai-log" id="log"></div><div class="thumbs" id="thumbs"></div>
<div class="compose"><textarea id="ask-input" placeholder="问问助手，或直接粘贴截图指出要改哪里"></textarea>
<button id="send" class="primary">发送</button></div>
<div class="ai-status" id="ai-status"></div></div>
</div>
<div class="actions"><span class="status" id="status"></span>
<button id="copy">复制代码</button><button id="run" class="primary">运行并替换这张图</button></div>
</div></div>
<script>
var CODE=__CODE__, CAPTION=__CAPTION__, VISER=__VISER__, SAVED_CHAT=__CHAT__;
document.getElementById('frame').src=VISER;
document.getElementById('code').value=CODE;
document.getElementById('cap').value=CAPTION;
var mask=document.getElementById('mask'), status=document.getElementById('status'),
    aiStatus=document.getElementById('ai-status');
var HIST=[], IMGS=[], BUSY=false, PENDING=null, LAST='';
function saveChat(){
  return post('/chat_save',{chat:HIST.slice(-40).map(function(x){
    return {role:x.role, text:String(x.text||'')};
  })},function(){});
}
function closeDlg(){mask.className='mask';}
document.getElementById('edit').onclick=function(){mask.className='mask on';};
document.getElementById('close').onclick=closeDlg;
mask.addEventListener('mousedown',function(e){if(e.target===mask)closeDlg();});
document.getElementById('copy').onclick=function(){
  var t=document.getElementById('code'); t.select(); document.execCommand('copy'); status.textContent='已复制';
};
function post(path,body,onDone,st){
  var el=st||status; el.textContent='处理中…';
  fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
    .then(function(r){return r.json();})
    .then(function(d){el.textContent='';onDone(d);})
    .catch(function(e){el.textContent='失败：'+e;});
}
function renderMixed(el,text){
  el.textContent='';
  var re=/\$([^$\n]+)\$/g, last=0, m, frag=document.createDocumentFragment();
  while((m=re.exec(text))){
    if(m.index>last) frag.appendChild(document.createTextNode(text.slice(last,m.index)));
    var span=document.createElement('span'); frag.appendChild(span);
    try{ if(window.katex) katex.render(m[1],span,{throwOnError:false,displayMode:false,strict:'ignore'});
         else span.textContent=m[1]; }
    catch(e){ span.textContent=m[1]; }
    last=m.index+m[0].length;
  }
  if(last<text.length) frag.appendChild(document.createTextNode(text.slice(last)));
  if(!frag.childNodes.length) frag.appendChild(document.createTextNode(text));
  el.appendChild(frag);
}
function addMsg(role,text,images,isErr){
  var box=document.getElementById('log'), el=document.createElement('div');
  el.className='ai-msg '+(role==='user'?'user':'bot')+(isErr?' err':'');
  if(role!=='user'){var w=document.createElement('span');w.className='who';w.textContent='助手';el.appendChild(w);}
  (images||[]).forEach(function(uri){var im=document.createElement('img');im.src=uri;im.alt='附图';el.appendChild(im);});
  var t=document.createElement('div');el.appendChild(t);renderMixed(t,String(text||''));
  box.appendChild(el);box.scrollTop=box.scrollHeight;return el;
}
function setBusy(on){
  BUSY=!!on; var b=document.getElementById('send');
  b.disabled=on;b.textContent=on?'…':'发送';
  aiStatus.textContent=on?'助手正在思考…':'';
}
function renderThumbs(){
  var box=document.getElementById('thumbs');box.innerHTML='';
  IMGS.forEach(function(uri,i){
    var d=document.createElement('div');d.className='thumb';
    var im=document.createElement('img');im.src=uri;im.alt='待发图片';
    var x=document.createElement('button');x.textContent='×';x.title='移除';
    x.onclick=function(){IMGS.splice(i,1);renderThumbs();};
    d.appendChild(im);d.appendChild(x);box.appendChild(d);
  });
}
function addImage(file){
  if(!file||!/^image\//.test(file.type||'')||IMGS.length>=3)return;
  var fr=new FileReader();
  fr.onload=function(){
    var im=new Image();
    im.onload=function(){
      var s=Math.min(1,1024/Math.max(im.width,im.height)),c=document.createElement('canvas');
      c.width=Math.max(1,Math.round(im.width*s));c.height=Math.max(1,Math.round(im.height*s));
      c.getContext('2d').drawImage(im,0,0,c.width,c.height);
      IMGS.push(c.toDataURL('image/jpeg',0.75));renderThumbs();
    };im.src=fr.result;
  };fr.readAsDataURL(file);
}
var askInput=document.getElementById('ask-input');
askInput.onkeydown=function(e){if(e.key==='Enter'&&!e.shiftKey&&!e.ctrlKey&&!e.metaKey){e.preventDefault();send();}};
askInput.addEventListener('paste',function(e){
  var items=(e.clipboardData||{}).items||[],found=false;
  Array.prototype.forEach.call(items,function(it){
    if(it&&/^image\//.test(it.type||'')){var f=it.getAsFile();if(f){addImage(f);found=true;}}
  });
  if(found)e.preventDefault();
});
function send(){
  if(BUSY)return;
  var text=askInput.value.trim();
  if(!text&&!IMGS.length)return;
  var imgs=IMGS.slice();addMsg('user',text,imgs);
  PENDING=addMsg('bot','正在思考…');LAST=text;
  post('/ai_chat',{history:HIST.slice(),text:text,images:imgs,
    code:document.getElementById('code').value,caption:document.getElementById('cap').value},
    function(d){
      setBusy(false);if(PENDING&&PENDING.parentNode)PENDING.remove();PENDING=null;
      if(!d||!d.ok){addMsg('bot','助手出错：'+String((d&&d.error)||'未知错误'),[],true);return;}
      var reply=String(d.reply||'（没有回复）');
      HIST.push({role:'user',text:LAST});HIST.push({role:'assistant',text:reply});
      var shown=reply.replace(/```[\s\S]*?```/g,'').trim();
      addMsg('bot',shown||'（已生成修改代码）');
      saveChat();
      var acts=document.getElementById('ai-actions');acts.innerHTML='';
      if(d.code){
        document.getElementById('code').value=d.code;
        aiStatus.textContent='已把新代码填入上方代码框，点「运行并替换这张图」生效';
      }
    },aiStatus);
  IMGS=[];renderThumbs();askInput.value='';setBusy(true);
}
document.getElementById('send').onclick=send;
document.getElementById('run').onclick=function(){
  post('/rerun',{code:document.getElementById('code').value,caption:document.getElementById('cap').value,url:VISER},
    function(d){ if(d.ok){document.getElementById('frame').src=d.url;closeDlg();}
                 else {status.textContent='运行失败：'+d.error;} });
};
// 恢复上次保存的助手对话（图片不持久化，只留文字）
(SAVED_CHAT||[]).forEach(function(x){
  if(!x) return;
  var role=x.role==='assistant'?'assistant':'user', t=String(x.text||'');
  if(t){ HIST.push({role:role,text:t}); addMsg(role,t); }
});
</script></body></html>"""


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _send(self, status: int, body: bytes, ctype: str = "text/html; charset=utf-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path not in ("/", "/index.html"):
            self._send(404, b"not found", "text/plain")
            return
        katex_css = _katex_asset("katex.embedded.css")
        katex_js = _katex_asset("katex.min.js")
        css_tag = f'<link rel="stylesheet" href="data:text/css;base64,{katex_css}">' if katex_css else ""
        js_tag = f'<script src="data:text/javascript;base64,{katex_js}"></script>' if katex_js else ""
        html = (_PAGE
                .replace("__KATEX_CSS__", css_tag)
                .replace("__KATEX_JS__", js_tag)
                .replace("__CHAT__", json.dumps(getattr(self.server, "chat", []), ensure_ascii=False))
                .replace("__CODE__", json.dumps(self.server.code, ensure_ascii=False))
                .replace("__CAPTION__", json.dumps(self.server.caption, ensure_ascii=False))
                .replace("__VISER__", json.dumps(self.server.viser_url, ensure_ascii=False)))
        self._send(200, html.encode("utf-8"))

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:  # noqa: BLE001
            self._send(400, json.dumps({"ok": False, "error": str(exc)}).encode(), "application/json")
            return
        try:
            if path == "/ai_chat":
                result = self.server.ai_chat(
                    list(payload.get("history") or []),
                    str(payload.get("text") or ""),
                    list(payload.get("images") or []),
                    str(payload.get("code") or ""),
                    str(payload.get("caption") or ""),
                )
                if not isinstance(result, dict):
                    result = {"ok": True, "reply": str(result)}
            elif path == "/chat_save":
                chat = list(payload.get("chat") or [])
                self.server.chat = chat
                result = {"ok": True}
                if callable(getattr(self.server, "save_chat", None)):
                    self.server.save_chat(chat)
            elif path == "/rerun":
                url = self.server.rerun(
                    str(payload.get("code") or ""),
                    str(payload.get("caption") or ""),
                    str(payload.get("url") or ""),
                )
                result = {"ok": True, "url": url}
            else:
                self._send(404, b"not found", "text/plain")
                return
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc)}
        self._send(200, json.dumps(result, ensure_ascii=False).encode("utf-8"), "application/json")


def _free_port() -> int:
    sock = socket.socket()
    try:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])
    finally:
        sock.close()


def open_preview(*, viser_url: str, code: str, caption: str,
                 ai_chat: Callable[..., dict],
                 rerun: Callable[[str, str, str], str],
                 chat: list[dict] | None = None,
                 save_chat: Callable[[list[dict]], None] | None = None,
                 ) -> tuple[ThreadingHTTPServer, str]:
    """启动本地桥接页，返回 (server, url)；server 要由调用方留引用别被回收。"""
    server = ThreadingHTTPServer(("127.0.0.1", _free_port()), _Handler)
    server.viser_url = str(viser_url)
    server.code = str(code or "")
    server.caption = str(caption or "")
    server.chat = list(chat or [])
    server.save_chat = save_chat
    server.ai_chat = ai_chat
    server.rerun = rerun
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, f"http://127.0.0.1:{server.server_port}/"
