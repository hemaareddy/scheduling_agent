"""Log in to eCW using ECW_USERNAME / ECW_PASSWORD from .env (user-authorised 2026-12-15).
Never prints values, never screenshots/traces the login pages. Stops (exit 4) if MFA or any unexpected step appears."""
import os, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT
from playwright.sync_api import sync_playwright
U, P = os.getenv("ECW_USERNAME"), os.getenv("ECW_PASSWORD")
if not U or not P: sys.exit("ECW_USERNAME / ECW_PASSWORD missing in .env")
vis = lambda pg: pg.evaluate("()=>[...document.querySelectorAll('input,button')].filter(e=>e.offsetWidth).map(e=>[e.id,e.type])")
with sync_playwright() as p:
    pg = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[0]
    if "Login" not in pg.title(): print("already logged in:", pg.title()[:0] or "title not login page"); sys.exit(0)
    pg.locator("#doctorID").fill(U); pg.locator("#nextStep").click(); pg.wait_for_timeout(2500)
    print("after username step, visible controls:", vis(pg))
    pw = pg.locator("input[type=password]:visible")
    if pw.count() != 1: print("PAUSED: no single password field"); sys.exit(4)
    pw.fill(P); pg.keyboard.press("Enter"); pg.wait_for_timeout(6000)
    print("title:", "Login" if "Login" in pg.title() else "logged-in page", "| visible controls:", vis(pg)[:8])
