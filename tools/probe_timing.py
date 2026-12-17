"""Read-only probe: perform one UI action, record requests, DOM loading
indicators (class names only) and time-to-idle. Never logs request bodies/URLs
with query strings."""
import time, re
OBS = r"""() => { window.__seen = {}; window.__mo && window.__mo.disconnect();
 window.__mo = new MutationObserver(ms => { for (const m of ms) for (const n of [...m.addedNodes, m.target]) {
   if (n.nodeType!==1) continue; const c=(typeof n.className==='string'?n.className:'')+' '+(n.id||'');
   if (/load|spinner|busy|wait|mask|progress|overlay|blockUI|modal-backdrop/i.test(c) && !n.closest('.fc-event')) { const k=n.tagName.toLowerCase()+'#'+(n.id||'')+'.'+(typeof n.className==='string'?n.className.trim().split(/\s+/).slice(0,3).join('.'):''); window.__seen[k]=(window.__seen[k]||0)+1; } } });
 window.__mo.observe(document.body,{subtree:true,childList:true,attributes:true,attributeFilter:['class','style']}); }"""

def probe(page, action, quiet_ms=800, max_s=30):
    reqs = []
    t0 = time.perf_counter()
    on_req = lambda r: reqs.append((time.perf_counter()-t0, r.method, re.sub(r"[?#].*$","",r.url)[-70:]))
    on_res = lambda r: reqs.append((time.perf_counter()-t0, "done", re.sub(r"[?#].*$","",r.url)[-70:]))
    page.evaluate(OBS)
    page.on("request", on_req); page.on("requestfinished", on_res)
    t0 = time.perf_counter(); action()
    last = time.perf_counter()
    n = 0
    while time.perf_counter()-t0 < max_s:
        page.wait_for_timeout(100)
        if len(reqs) != n: n = len(reqs); last = time.perf_counter()
        if n and time.perf_counter()-last > quiet_ms/1000: break
        if not n and time.perf_counter()-t0 > 3: break
    idle = (last - t0) if n else None
    seen = page.evaluate("window.__seen")
    page.remove_listener("request", on_req); page.remove_listener("requestfinished", on_res)
    return {"network_idle_s": round(idle,2) if idle else None, "n_events": n,
            "requests": [r for r in reqs if r[1]!="done"][:8], "indicators": seen}
