"""Settings page for RiyAgent: turn plugins and tool categories on or off. Token-protected.

Mounted by web_server.py with setup(app, WEB_TOKEN).
"""
import json
import os
import secrets
import sys
from pathlib import Path

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse

BASE = Path(__file__).resolve().parent
AGENT_OPS = BASE / "agent_ops"
REGISTRY = BASE / "workspace" / "tool_registry.json"
STATE = AGENT_OPS / "plugins_state.json"


def _plugins_api():
    if str(AGENT_OPS) not in sys.path:
        sys.path.insert(0, str(AGENT_OPS))
    import plugins
    return plugins


def _read_registry():
    return json.loads(REGISTRY.read_text(encoding="utf-8"))


def _write_json(path, data):
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _snapshot():
    reg = _read_registry()
    tools = [{"name": k, "enabled": bool(v.get("enabled", False))} for k, v in reg.get("tools", {}).items()]
    return {"plugins": _plugins_api().all_plugins(), "tools": tools}


def setup(app, web_token):
    def _ok(tok):
        return secrets.compare_digest(str(tok or "").encode(), web_token.encode())

    @app.get("/settings", response_class=HTMLResponse)
    async def settings_page():
        return HTMLResponse(PAGE, headers={"Cache-Control": "no-store"})

    @app.get("/api/settings")
    async def api_get(request: Request):
        if not _ok(request.headers.get("x-token") or request.query_params.get("t")):
            return JSONResponse({"error": "غير مصرّح"}, status_code=401)
        return JSONResponse(_snapshot())

    @app.post("/api/settings")
    async def api_set(request: Request):
        if not _ok(request.headers.get("x-token")):
            return JSONResponse({"error": "غير مصرّح"}, status_code=401)
        body = await request.json()
        kind, name, enabled = body.get("kind"), str(body.get("name", "")), bool(body.get("enabled"))
        if kind == "plugin":
            known = {p["name"] for p in _plugins_api().all_plugins()}
            if name not in known:
                return JSONResponse({"error": "إضافة غير معروفة"}, status_code=400)
            state = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {"disabled_plugins": []}
            off = set(state.get("disabled_plugins", []))
            (off.discard if enabled else off.add)(name)
            state["disabled_plugins"] = sorted(off)
            _write_json(STATE, state)
        elif kind == "tool":
            reg = _read_registry()
            if name not in reg.get("tools", {}):
                return JSONResponse({"error": "فئة غير معروفة"}, status_code=400)
            reg["tools"][name]["enabled"] = enabled
            _write_json(REGISTRY, reg)
        else:
            return JSONResponse({"error": "نوع غير معروف"}, status_code=400)
        return JSONResponse({"ok": True, "note": "تم الحفظ. الإضافات تُطبَّق في Telegram بعد إعادة تشغيل المستمع."})


PAGE = """<!DOCTYPE html><html lang="ar" dir="rtl"><head><meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>الإعدادات</title><style>
body{font-family:'Segoe UI',Tahoma,sans-serif;background:#081a2c;color:#e6f7ff;margin:0;padding:16px}
h1{font-size:1.2rem} h2{font-size:1rem;color:#7fd0ff;margin-top:22px}
.row{display:flex;justify-content:space-between;align-items:center;gap:10px;padding:10px;border:1px solid #2b6a9a;border-radius:10px;margin:8px 0;background:#0b2238}
.name{font-weight:bold} .desc{font-size:.85rem;color:#9fc7e0;margin-top:3px}
.msg{margin:10px 0;color:#9fe6b0} .err{color:#ff9a9a}
a{color:#7fd0ff} input[type=checkbox]{width:22px;height:22px}
</style></head><body>
<h1>🧩 الإعدادات والإضافات</h1>
<p><a href="/">← الدردشة</a></p>
<div id="msg" class="msg"></div>
<h2>الإضافات</h2><div id="plugins"></div>
<h2>فئات الأدوات</h2><div id="tools"></div>
<script>
const tok = (()=>{try{return localStorage.getItem('riy_t')||''}catch(e){return ''}})() ||
  new URLSearchParams(location.hash.slice(1)).get('t') || '';
function say(t, bad){const m=document.getElementById('msg'); m.textContent=t; m.className='msg'+(bad?' err':'');}
async function load(){
  const r = await fetch('/api/settings', {headers:{'X-Token': tok}});
  if(!r.ok){ say('غير مصرّح. افتح الرابط الذي يحوي الرمز أولاً.', true); return; }
  const d = await r.json();
  render('plugins', d.plugins, 'plugin');
  render('tools', d.tools, 'tool');
}
function render(id, items, kind){
  const box = document.getElementById(id); box.innerHTML='';
  for(const it of items){
    const row = document.createElement('div'); row.className='row';
    const left = document.createElement('div');
    left.innerHTML = '<div class="name"></div>' + (it.description ? '<div class="desc"></div>' : '');
    left.querySelector('.name').textContent = it.name;
    if(it.description) left.querySelector('.desc').textContent = it.description;
    const cb = document.createElement('input'); cb.type='checkbox'; cb.checked = !!it.enabled;
    cb.onchange = async () => {
      const r = await fetch('/api/settings', {method:'POST', headers:{'X-Token': tok, 'Content-Type':'application/json'},
        body: JSON.stringify({kind, name: it.name, enabled: cb.checked})});
      const j = await r.json().catch(()=>({}));
      if(!r.ok){ cb.checked = !cb.checked; say(j.error || 'تعذّر الحفظ', true); }
      else say(j.note || 'تم الحفظ');
    };
    row.appendChild(left); row.appendChild(cb); box.appendChild(row);
  }
}
load();
</script></body></html>"""
