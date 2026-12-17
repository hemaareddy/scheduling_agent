"""Persistent headed browser with a CDP port so automation scripts can attach.
Log in manually in this window (credentials never touched by code). Profile
lives in .auth/profile (gitignored). Leave running; stop with Ctrl+C."""
import sys, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import ROOT, base_url
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    ctx = p.chromium.launch_persistent_context(
        str(ROOT / ".auth" / "profile"), headless=False,
        viewport={"width": 1600, "height": 900},
        args=["--remote-debugging-port=9222", "--remote-debugging-address=127.0.0.1"])
    page = ctx.pages[0] if ctx.pages else ctx.new_page()
    page.goto(base_url())
    print("READY - browser open on CDP 127.0.0.1:9222", flush=True)
    while True:
        time.sleep(5)
