"""Helper: attach to the persistent browser and capture numbered evidence.
Usage in scripts:  from attach import session; with session() as (page, snap): ..."""
import sys, pathlib, json, re
from contextlib import contextmanager
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT
from _dom import dump, MASK_CSS
from playwright.sync_api import sync_playwright

@contextmanager
def session(stage="stage1"):
    shots = ROOT / "docs" / "screenshots" / stage; shots.mkdir(parents=True, exist_ok=True)
    doms = ROOT / "recordings" / "raw" / "dom"; doms.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = b.contexts[0]
        page = ctx.pages[-1]
        def snap(label):
            n = len(list(shots.glob("*.png"))) + 1
            slug = re.sub(r"[^a-z0-9]+", "-", label.lower()).strip("-")
            h = page.add_style_tag(content=MASK_CSS)   # mask patient text in events
            try: page.screenshot(path=str(shots / f"{n:02d}_{slug}.png"), timeout=15000)
            finally: h.evaluate('e => e.remove()')
            (doms / f"{stage}_{n:02d}_{slug}.json").write_text(json.dumps(dump(page), indent=1))
            return f"{n:02d}_{slug}"
        yield page, snap
