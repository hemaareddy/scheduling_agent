"""Live session tests (headed, manual login).

  python -m session_manager.cli probe --confirm-live      # which indicators exist on which screen
  python -m session_manager.cli run   --confirm-live      # 5-minute polling test (60 min by default)

--confirm-live is REQUIRED: by passing it you state that (a) the eCW account used is
authorised for this test and (b) you have checked that a second concurrent session of that
account will not disturb the other running automations (this tool cannot know either).
Only ECW_BASE_URL is read from .env; ECW_USERNAME / ECW_PASSWORD are never read or typed.
"""

from __future__ import annotations

import argparse
import asyncio
import socket
import sys
from pathlib import Path

from dotenv import dotenv_values

from .detection import DEFAULT_INDICATORS, safe_path
from .manager import LoginTimeout, SessionManager, SessionNotAuthenticated
from .poll_test import run_poll_test
from .recorder import Recorder

ROOT = Path(__file__).resolve().parents[1]
LOG_DIR = ROOT / "logs" / "session_test"          # logs/ is git-ignored


def base_url_from_env() -> str:
    url = (dotenv_values(ROOT / ".env").get("ECW_BASE_URL") or "").strip()   # this key only
    if not url:
        sys.exit("Set ECW_BASE_URL in .env")
    return url


def warn_if_other_browser() -> None:
    try:
        with socket.create_connection(("127.0.0.1", 9222), timeout=0.5):
            print("WARNING: something is listening on 127.0.0.1:9222 (the existing tools/browser_up.py "
                  "automation browser?). It is NOT touched, but it may hold a live session of the same "
                  "account. Confirm concurrent sessions are allowed before continuing.", flush=True)
    except OSError:
        pass


async def _ainput(prompt: str) -> str:
    return await asyncio.to_thread(input, prompt)


async def cmd_run(a) -> int:
    rec = Recorder(LOG_DIR)
    mgr = SessionManager(base_url_from_env(), headless=False, channel=a.channel,
                         indicators=tuple(a.indicator or DEFAULT_INDICATORS), recorder=rec)
    print(f"run id {rec.run_id}; events -> {rec.events_path}", flush=True)
    await mgr.start()
    try:
        await mgr.wait_for_manual_login(timeout_s=a.login_timeout)
        print("\nAuthenticated. Navigate to the SCHEDULING screen now and leave the window alone "
              "(this is an IDLE test: do not click in the window; do not close it).", flush=True)
        await _ainput("Press Enter when the scheduling screen is showing, to start the poll test... ")
        chk = await mgr.ensure_authenticated(record=True)
        if not chk.ok:
            print(f"Not starting: current screen reports {chk.status.value} ({chk.reason}). "
                  "Run `probe` first to find an indicator that exists on this screen.", flush=True)
            return 3
        summary = await run_poll_test(
            mgr, rec, interval_s=a.interval * 60, duration_s=a.duration * 60,
            checkpoints_s=tuple(float(c) * 60 for c in a.checkpoints.split(",")))
        print("\nSUMMARY:", summary, flush=True)
        return 0
    except (LoginTimeout, SessionNotAuthenticated) as e:
        rec.emit("aborted", error=str(e))
        print("ABORTED:", e, flush=True)
        return 2
    finally:
        await mgr.close()


async def cmd_probe(a) -> int:
    rec = Recorder(LOG_DIR, run_id=None)
    mgr = SessionManager(base_url_from_env(), headless=False, channel=a.channel,
                         indicators=tuple(a.indicator or DEFAULT_INDICATORS), recorder=rec)
    await mgr.start()
    try:
        await mgr.wait_for_manual_login(timeout_s=a.login_timeout)
        page = await mgr.authenticated_page()
        while True:
            label = (await _ainput("\nGo to the screen to test, then type a label (e.g. home, scheduler) "
                                   "and press Enter (q = quit): ")).strip()
            if label.lower() == "q":
                break
            chk = await mgr.ensure_authenticated()
            ids: dict[str, list[str]] = {}
            for i, fr in enumerate(page.frames):
                try:   # element IDS of the jellybean menu only: no text, no values
                    found = await fr.evaluate("[...document.querySelectorAll('[id^=\"jellybean-\"]')].map(e=>e.id)")
                except Exception:  # noqa: BLE001
                    found = []
                if found:
                    ids[f"frame{i}"] = sorted(set(found))[:40]
            rec.emit("probe", screen=label, **chk.to_dict(), jellybean_ids=ids,
                     candidates={s: chk.indicator_hits.get(s) for s in mgr.indicators})
            print(f"  [{label}] path={safe_path(page.url)} status={chk.status.value} ({chk.reason}) "
                  f"indicator_hits={chk.indicator_hits} frames={chk.frames} check_ms={chk.duration_ms:.0f}\n"
                  f"  jellybean ids by frame: {ids or 'none'}", flush=True)
        return 0
    finally:
        await mgr.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="session_manager.cli", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("run", "probe"):
        p = sub.add_parser(name)
        p.add_argument("--confirm-live", action="store_true",
                       help="REQUIRED: account is authorised and concurrent-session behaviour was checked")
        p.add_argument("--channel", default=None, help="e.g. msedge (default: bundled chromium)")
        p.add_argument("--indicator", action="append", help="CSS selector; repeatable (default #jellybean-panelLink4)")
        p.add_argument("--login-timeout", type=float, default=900, help="seconds to wait for the manual login")
        if name == "run":
            p.add_argument("--interval", type=float, default=5, help="minutes between polls")
            p.add_argument("--duration", type=float, default=60, help="minutes to run")
            p.add_argument("--checkpoints", default="5,15,30,60", help="minutes, comma separated")
    a = ap.parse_args(argv)
    if not a.confirm_live:
        sys.exit("Refusing to start a live eCW session without --confirm-live (see --help).")
    warn_if_other_browser()
    return asyncio.run(cmd_run(a) if a.cmd == "run" else cmd_probe(a))


if __name__ == "__main__":
    raise SystemExit(main())
