"""Step 3 - guided walkthrough with numbered screenshots + structural DOM dump.
Navigate manually; at each stage type a short label and press Enter to capture.
Type 'q' to finish. Dumps contain NO free text from grids/cells (patient names
can live there): only tag/id/class/role/aria/name/placeholder, plus text for
button/label/option/select. URLs are logged without query strings.
Screenshots may still show PHI -> they stay gitignored; review before sharing."""
import sys, json, pathlib, re
from datetime import datetime
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT, STATE, base_url
from playwright.sync_api import sync_playwright

stage = sys.argv[1] if len(sys.argv) > 1 else "stage1"
shots = ROOT / "docs" / "screenshots" / stage
shots.mkdir(parents=True, exist_ok=True)
dumps = ROOT / "recordings" / "raw" / "dom"
dumps.mkdir(parents=True, exist_ok=True)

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
  document.querySelectorAll('select').forEach(s => { const o = attrs(s);
    o.options = [...s.options].map(x => ({value: x.value, label: x.text.trim().slice(0,60), selected: x.selected})); out.selects.push(o); });
  document.querySelectorAll('input,button,textarea,[role=button],[role=combobox],[role=listbox],[role=tab]').forEach(e => out.controls.push(attrs(e)));
  document.querySelectorAll('*').forEach(e => { const c = (e.className && e.className.baseVal === undefined) ? e.className : '';
    if (typeof c === 'string' && LOAD.test(c + ' ' + e.id)) out.loadingCandidates.push(attrs(e)); });
  document.querySelectorAll('iframe,frame').forEach(f => out.iframes.push(attrs(f)));
  return out; }
"""

def strip(u): return re.sub(r"[?#].*$", "", u)

with sync_playwright() as p:
    b = p.chromium.launch(headless=False)
    ctx = b.new_context(storage_state=str(STATE), viewport={"width": 1600, "height": 900})
    page = ctx.new_page()
    page.goto(base_url())
    n = 0
    print("Navigate manually. Enter a label to capture (e.g. 'scheduler-loaded'), 'q' to quit.")
    while True:
        label = input(f"[{n+1:02d}] label> ").strip()
        if label.lower() == "q": break
        n += 1
        slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-") or "step"
        png = shots / f"{n:02d}_{slug}.png"
        page.screenshot(path=str(png), full_page=False)
        frames = []
        for f in page.frames:
            try: frames.append({"url": strip(f.url), "name": f.name, "dom": f.evaluate(JS)})
            except Exception as e: frames.append({"url": strip(f.url), "error": str(e)[:100]})
        (dumps / f"{stage}_{n:02d}_{slug}.json").write_text(
            json.dumps({"label": label, "time": datetime.now().isoformat(), "page_url": strip(page.url), "frames": frames}, indent=1))
        print("  saved", png.name, "+ DOM dump,", len(frames), "frame(s)")
    b.close()
