"""Structural DOM dump (no free text from grid cells)."""
import re, json
JS = r"""
() => {
  const TEXT_OK = new Set(['BUTTON','LABEL','OPTION','LEGEND']);
  const LOAD = /load|spinner|busy|wait|mask|progress|overlay|refresh/i;
  const out = {selects: [], controls: [], loadingCandidates: [], iframes: []};
  const attrs = e => { const o = {tag: e.tagName.toLowerCase()};
    for (const a of ['id','name','class','role','type','title','placeholder','aria-label','aria-busy','data-testid','data-id','value'])
      if (e.getAttribute && e.getAttribute(a)) o[a] = e.getAttribute(a).slice(0,120);
    if (TEXT_OK.has(e.tagName)) o.text = (e.innerText||'').trim().slice(0,80);
    o.visible = !!(e.offsetWidth || e.offsetHeight); return o; };
  document.querySelectorAll('select').forEach(s => { if (s.closest('.fc-event')) return; const o = attrs(s);
    o.options = [...s.options].map(x => ({value: x.value, label: x.text.trim().slice(0,60), selected: x.selected})); out.selects.push(o); });
  document.querySelectorAll('input,button,textarea,[role=button],[role=combobox],[role=listbox],[role=tab]').forEach(e => { if (!e.closest('.fc-event,.infoPopUpNew-div')) out.controls.push(attrs(e)); });
  document.querySelectorAll('*').forEach(e => { const c = (e.className && e.className.baseVal === undefined) ? e.className : '';
    if (e.closest('.fc-event')) return; if (typeof c === 'string' && LOAD.test(c + ' ' + e.id)) out.loadingCandidates.push(attrs(e)); });
  document.querySelectorAll('iframe,frame').forEach(f => out.iframes.push(attrs(f)));
  return out; }
"""

def strip(u): return re.sub(r"[?#].*$", "", u)

def dump(page):
    frames = []
    for f in page.frames:
        try: frames.append({"url": strip(f.url), "name": f.name, "dom": f.evaluate(JS)})
        except Exception as e: frames.append({"url": strip(f.url), "error": str(e)[:100]})
    return {"page_url": strip(page.url), "frames": frames}


MASK_CSS = """
.fc-event *, .infoPopUpNew-div, .infoPopUpNew-div * { color: transparent !important; text-shadow: none !important; }
.fc-event p, .fc-event span, .fc-event i, .infoPopUpNew-div { visibility: hidden !important; }
"""
