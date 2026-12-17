"""Offline tests: pure detection + the manager against a LOCAL mock (real headless Chromium).
They prove the code paths work; they say NOTHING about how real eCW behaves."""
import asyncio
import sys
from pathlib import Path

import pytest
import pytest_asyncio

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from mock_ecw import MockEcw  # noqa: E402
from session_manager import AuthStatus, SessionManager, SessionNotAuthenticated  # noqa: E402
from session_manager.detection import Snapshot, classify_auth_text, decide, safe_path  # noqa: E402
from session_manager.poll_test import build_schedule, run_poll_test  # noqa: E402
from session_manager.recorder import NullRecorder  # noqa: E402

APP = "/mobiledoc/jsp/webemr/index.jsp"


# ------------------------------------------------------------------ pure logic
def snap(path, ind=0, pwd=0, on_base=True):
    return Snapshot(path=path, host="h", on_base_host=on_base, frames=1, password_visible=pwd,
                    indicator_hits={"#x": ind})


def test_decide_matrix():
    assert decide(snap(APP, ind=1))[0] is AuthStatus.AUTHENTICATED
    assert decide(snap("/mobiledoc/jsp/login.jsp", ind=1))[0] is AuthStatus.LOGIN_REDIRECT
    assert decide(snap("/mobiledoc/sso/start"))[0] is AuthStatus.LOGIN_REDIRECT
    assert decide(snap(APP, ind=1, pwd=1)) == (AuthStatus.LOGIN_REDIRECT, "password_field_visible")
    assert decide(snap(APP))[0] is AuthStatus.INDICATOR_MISSING
    assert decide(snap(APP), "VERIFICATION")[0] is AuthStatus.CHALLENGE
    assert decide(snap("/other"))[0] is AuthStatus.NOT_ON_APP
    assert decide(snap(APP, ind=1, on_base=False))[0] is AuthStatus.NOT_ON_APP  # other host: URL not proof


def test_classify_and_safe_path():
    assert classify_auth_text("Enter your verification code") == "VERIFICATION"
    assert classify_auth_text("I am not a robot") == "VERIFICATION"
    assert classify_auth_text("Incorrect password") == "INVALID"
    assert classify_auth_text("Schedule for Tuesday") is None and classify_auth_text(None) is None
    assert safe_path("https://h/mobiledoc/x/123456789?patient=Bob#frag") == "/mobiledoc/x/#"


def test_schedule_default_and_extra_checkpoint():
    assert build_schedule(300, 3600, (300, 900, 1800, 3600)) == [i * 300.0 for i in range(13)]
    assert 90.0 in build_schedule(60, 180, (90,))


# --------------------------------------------------------------- real browser
@pytest.fixture(scope="module")
def mock():
    m = MockEcw()
    yield m
    m.stop()


@pytest_asyncio.fixture
async def mgr(mock):
    m = SessionManager(mock.url, headless=True, check_timeout_s=5)
    await m.start()
    yield m
    await m.close()


async def go(mgr, mock, path):
    await mgr._page.goto(mock.url + path, wait_until="domcontentloaded")


@pytest.mark.asyncio
async def test_authenticated_and_check_is_readonly(mgr, mock):
    await go(mgr, mock, APP)
    nav = []
    mgr._page.on("framenavigated", lambda f: nav.append(f.url))
    before = len(mock.requests)
    results = [await mgr.ensure_authenticated() for _ in range(5)]
    assert all(r.status is AuthStatus.AUTHENTICATED for r in results)
    assert len(mock.requests) == before, "ensure_authenticated must not send requests"
    assert nav == [], "ensure_authenticated must not navigate"
    assert not results[0].text_inspected                    # indicator present: page text not even read
    print("\n  authenticated check ms:", [round(r.duration_ms, 1) for r in results])


@pytest.mark.asyncio
async def test_indicator_inside_iframe(mgr, mock):
    await go(mgr, mock, "/mobiledoc/jsp/webemr/framed.jsp")
    await mgr._page.wait_for_load_state("load")
    assert (await mgr.ensure_authenticated()).status is AuthStatus.AUTHENTICATED


@pytest.mark.asyncio
async def test_login_redirect_detected(mgr, mock):
    await go(mgr, mock, APP)
    assert (await mgr.ensure_authenticated()).ok
    await mgr._page.evaluate("location.href='/mobiledoc/jsp/login.jsp'")     # client-side bounce, as eCW does
    await mgr._page.wait_for_url("**/login.jsp")
    r = await mgr.ensure_authenticated()
    assert r.status is AuthStatus.LOGIN_REDIRECT and r.reason == "login_path"


@pytest.mark.asyncio
async def test_password_field_on_app_path(mgr, mock):
    await go(mgr, mock, "/mobiledoc/jsp/webemr/pwd_on_app.jsp")
    r = await mgr.ensure_authenticated()
    assert r.status is AuthStatus.LOGIN_REDIRECT and r.reason == "password_field_visible"


@pytest.mark.asyncio
async def test_challenge_detected(mgr, mock):
    await go(mgr, mock, "/mobiledoc/jsp/webemr/mfa.jsp")
    r = await mgr.ensure_authenticated()
    assert r.status is AuthStatus.CHALLENGE and r.text_inspected


@pytest.mark.asyncio
async def test_screen_without_indicator_is_ambiguous_not_expired(mgr, mock):
    await go(mgr, mock, "/mobiledoc/jsp/webemr/scheduler.jsp")
    r = await mgr.ensure_authenticated()
    assert r.status is AuthStatus.INDICATOR_MISSING
    with pytest.raises(SessionNotAuthenticated):
        await mgr.authenticated_page()
    # the same screen becomes AUTHENTICATED once the verified indicator for it is configured
    mgr.indicators = ("body",)
    assert (await mgr.ensure_authenticated()).status is AuthStatus.AUTHENTICATED


@pytest.mark.asyncio
async def test_not_on_app(mgr, mock):
    await go(mgr, mock, "/blank")
    assert (await mgr.ensure_authenticated()).status is AuthStatus.NOT_ON_APP


@pytest.mark.asyncio
async def test_page_closed(mgr, mock):
    await go(mgr, mock, APP)
    await mgr._context.new_page()                    # another tab must NOT be silently adopted
    await mgr._page.close()
    assert (await mgr.ensure_authenticated()).status is AuthStatus.PAGE_CLOSED


@pytest.mark.asyncio
async def test_browser_disconnected(mgr, mock):
    await go(mgr, mock, APP)
    await mgr._browser.close()                       # a person closing the window / a crash
    await asyncio.sleep(0.2)
    assert (await mgr.ensure_authenticated()).status is AuthStatus.BROWSER_DISCONNECTED


@pytest.mark.asyncio
async def test_checks_never_overlap(mgr, mock):
    await go(mgr, mock, APP)
    rs = await asyncio.gather(*[mgr.ensure_authenticated() for _ in range(4)])
    spans = sorted((r.started_utc, r.duration_ms) for r in rs)
    assert len(spans) == 4 and all(r.ok for r in rs)
    assert mgr._lock.locked() is False


@pytest.mark.asyncio
async def test_manual_login_wait_then_authenticated(mgr, mock):
    await go(mgr, mock, "/mobiledoc/jsp/login.jsp")

    async def human():
        await asyncio.sleep(1.2)
        await mgr._page.goto(mock.url + APP)

    t = asyncio.create_task(human())
    chk = await mgr.wait_for_manual_login(timeout_s=20, poll_s=0.3)
    await t
    assert chk.ok and mgr.manual_login_wait_s >= 1.2 and mgr.authenticated_utc
    m = mgr.measurements()
    assert m["browser_init_ms"] and m["first_auth_check_ms"] is not None


@pytest.mark.asyncio
async def test_poll_loop_sequential_records_and_stops_on_expiry(mgr, mock):
    await go(mgr, mock, APP)
    rec = NullRecorder()

    async def expire_later():
        await asyncio.sleep(1.3)
        await mgr._page.evaluate("location.href='/mobiledoc/jsp/login.jsp'")

    t = asyncio.create_task(expire_later())
    s = await run_poll_test(mgr, rec, interval_s=0.5, duration_s=5, checkpoints_s=(0.5, 1.0, 2.0))
    await t
    polls = [e for e in rec.events if e["event"] == "poll"]
    assert [p["status"] for p in polls][:3] == ["AUTHENTICATED"] * 3          # t=0, .5, 1.0
    assert s["stopped_reason"] == "terminal:LOGIN_REDIRECT"
    assert s["first_non_authenticated"]["status"] == "LOGIN_REDIRECT"
    offs = [p["actual_offset_s"] for p in polls]
    assert offs == sorted(offs) and all(b - a >= 0.4 for a, b in zip(offs, offs[1:])), "polls must be spaced"
    assert set(s["checkpoints"].values()) <= {"AUTHENTICATED", "NOT_REACHED"}
    print("\n  poll summary:", {k: s[k] for k in ("polls", "status_counts", "auth_check_ms", "max_drift_s")})
