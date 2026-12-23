"""把 Viser 前端面板收敛成正常使用需要的样子。

Viser 自带一整套调试面板：服务地址、保存画面、轨道中心、开发设置、场景树。
日常看几何图只需要「重置视角 / 保存画面」和参数控件，所以这里在它自带的
index.html 末尾注入一小段脚本：隐藏调试项，把剩下的英文翻成中文。

不改 Viser 源码、不重新打包前端；源码环境和 PyInstaller 解包目录都能用。
"""

from __future__ import annotations

from pathlib import Path

import viser

_MARK = "<!-- ds-simplify-viser -->"

_SCRIPT = r"""
<!-- ds-simplify-viser -->
<script>
(function () {
  var map = {
    "Save Canvas": "保存画面",
    "Reset View": "重置视角",
    "Server URL": "服务地址",
    "Orbit Origin Tool": "轨道中心工具",
    "Dev Settings": "开发设置",
    "Scene tree": "场景树",
    "Configuration & diagnostics": "配置与诊断",
    "Return to GUI": "返回界面",
    "Control panel": "控制面板",
    "Connected": "已连接",
    "Connecting...": "连接中…",
    "Inactive": "未连接"
  };

  function translate() {
    var tw = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, null, false);
    var node;
    while ((node = tw.nextNode())) {
      var s = node.nodeValue;
      if (!s) continue;
      var out = s;
      for (var k in map) {
        if (out.indexOf(k) >= 0) out = out.split(k).join(map[k]);
      }
      if (out !== s) node.nodeValue = out;
    }
  }

  function leaf(text) {
    var els = document.querySelectorAll('label,span,div,p,button');
    for (var i = 0; i < els.length; i++) {
      var el = els[i];
      if (el.children.length === 0 && el.textContent.trim() === text) return el;
    }
    return null;
  }

  function hide(el) {
    if (el) el.style.setProperty('display', 'none', 'important');
  }

  function patch() {
    if (!document.body) return;
    translate();

    // ws:// 地址是本地调试/重连用的，正常使用不需要。
    var inputs = document.querySelectorAll('input');
    for (var i = 0; i < inputs.length; i++) {
      var v = inputs[i].value || '';
      if (v.indexOf('ws://') === 0 || v.indexOf('wss://') === 0) {
        hide(inputs[i].closest('.mantine-Input-root') || inputs[i].parentElement);
      }
    }

    // 高级调试项：轨道中心、开发设置。Mantine 复选框根是
    // .mantine-Checkbox-root，label 只是里面的文字，必须藏整个根。
    ['轨道中心工具', '开发设置'].forEach(function (label) {
      var span = leaf(label);
      hide(span && span.closest('.mantine-Checkbox-root'));
    });
    var tree = leaf('场景树');
    hide(tree && tree.parentElement);
    // 场景树上面的分隔线也没用了；Viser 面板里只有这一条。
    var dividers = document.querySelectorAll('.mantine-Divider-root');
    for (var j = 0; j < dividers.length; j++) hide(dividers[j]);
  }

  patch();
  setInterval(patch, 400);
  window.addEventListener('DOMContentLoaded', patch);
})();
</script>
"""


def patch_client() -> bool:
    """给当前 Viser 客户端注入精简脚本；已注入或不可写时返回 False。"""
    try:
        root = Path(viser.__file__).resolve().parent
        index = root / "client" / "build" / "index.html"
        if not index.is_file():
            return False
        html = index.read_text(encoding="utf-8")
        start = html.find(_MARK)
        if start >= 0:
            # 已有旧版精简脚本：整段替换，方便升级时改策略。
            end = html.find("</script>", start)
            if end < 0:
                return False
            end += len("</script>")
            new_html = html[:start] + _SCRIPT.strip() + html[end:]
            if new_html == html:
                return False
            index.write_text(new_html, encoding="utf-8")
            return True
        if "</body>" not in html:
            return False
        index.write_text(html.replace("</body>", _SCRIPT + "\n  </body>", 1), encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001 - 只读环境跳过精简，不影响绘图本身
        return False
