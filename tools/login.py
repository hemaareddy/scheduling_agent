"""Step 1 - NOT recorded. Opens a plain browser; log in manually (incl. any MFA).
When you are fully logged in, return to this terminal and press Enter: the
session is saved to .auth/state.json (gitignored). Credentials are never read."""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from _common import STATE, base_url
from playwright.sync_api import sync_playwright

with sync_playwright() as p:
    b = p.chromium.launch(headless=False)
    ctx = b.new_context()
    page = ctx.new_page()
    page.goto(base_url())
    input("Log in manually in the browser. When logged in, press Enter here... ")
    STATE.parent.mkdir(exist_ok=True)
    ctx.storage_state(path=str(STATE))
    print("Session saved to", STATE, "(treat like a credential)")
    b.close()
