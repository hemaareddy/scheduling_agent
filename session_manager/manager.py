"""SessionManager: one browser, one context, one page, kept alive for the service
lifetime. Independent of any scheduling code: a scheduling module takes the
authenticated Playwright ``Page`` from ``authenticated_page()``.

Phase 1 scope (deliberately narrow):
  * headed browser, HUMAN logs in (no credentials read, no MFA / CAPTCHA automation,
    no dialog dismissal, nothing typed or clicked);
  * ``ensure_authenticated()`` is READ-ONLY: it never navigates, reloads, clicks,
    types or sends requests. It inspects the current URL, the DOM of every frame and,
    only when the indicator is absent, the page text (in memory, never logged);
  * it never logs in again, never recycles the browser, never persists or restores a
    session (no storage_state, no persistent profile).
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass, field

from playwright.async_api import Browser, BrowserContext, Page, Playwright, async_playwright

from .detection import (DEFAULT_INDICATORS, AuthStatus, Snapshot, classify_auth_text, decide,
                        host_of, safe_path)
from .recorder import NullRecorder, Recorder, utcnow

VIEWPORT = {"width": 1600, "height": 900}


class SessionNotAuthenticated(RuntimeError):
    def __init__(self, status: AuthStatus, reason: str):
        super().__init__(f"session not authenticated: {status.value} ({reason})")
        self.status, self.reason = status, reason


class LoginTimeout(RuntimeError):
    pass


@dataclass
class AuthCheck:
    status: AuthStatus
    reason: str
    started_utc: str
    duration_ms: float
    path: str = "?"
    frames: int = 0
    password_visible: int = 0
    indicator_hits: dict[str, int] = field(default_factory=dict)
    text_inspected: bool = False

    @property
    def ok(self) -> bool:
        return self.status is AuthStatus.AUTHENTICATED

    def to_dict(self) -> dict:
        d = asdict(self)
        d["status"] = self.status.value
        return d


class SessionManager:
    def __init__(self, base_url: str, *, headless: bool = False, channel: str | None = None,
                 indicators: tuple[str, ...] = DEFAULT_INDICATORS, check_timeout_s: float = 10.0,
                 recorder: Recorder | None = None):
        if not base_url.lower().startswith("https://") and not base_url.startswith("http://127.0.0.1"):
            raise ValueError("base_url must be https (or http://127.0.0.1 for local tests)")
        self.base_url = base_url
        self.base_host = host_of(base_url)
        self.headless = headless
        self.channel = channel
        self.indicators = tuple(indicators)
        self.check_timeout_s = check_timeout_s
        self.rec = recorder or NullRecorder()
        self._pw: Playwright | None = None
        self._browser: Browser | None = None
        self._context: BrowserContext | None = None
        self._page: Page | None = None
        self._lock = asyncio.Lock()          # a check can never overlap another check
        self._disconnected = False
        self._page_closed = False
        self.last_check: AuthCheck | None = None
        # measurements
        self.browser_init_ms: float | None = None
        self.init_breakdown_ms: dict[str, float] = {}
        self.initial_goto_ms: float | None = None
        self.started_utc: str | None = None
        self.authenticated_utc: str | None = None
        self.manual_login_wait_s: float | None = None
        self.first_auth_check_ms: float | None = None
        self.challenge_seen = False

    # ---------------------------------------------------------------- lifecycle
    async def start(self) -> None:
        """Launch the browser, context and page, then open the base URL (the only
        navigation this class ever performs)."""
        if self._browser is not None:
            raise RuntimeError("already started")
        self.started_utc = utcnow()
        t0 = time.perf_counter()
        self._pw = await async_playwright().start()
        t1 = time.perf_counter()
        self._browser = await self._pw.chromium.launch(headless=self.headless, channel=self.channel)
        t2 = time.perf_counter()
        self._browser.on("disconnected", self._on_disconnected)
        self._context = await self._browser.new_context(viewport=VIEWPORT)
        self._context.set_default_timeout(30_000)
        self._page = await self._context.new_page()
        self._page.on("close", lambda *_: setattr(self, "_page_closed", True))
        t3 = time.perf_counter()
        self.init_breakdown_ms = {"playwright_start": (t1 - t0) * 1000, "browser_launch": (t2 - t1) * 1000,
                                  "context_and_page": (t3 - t2) * 1000}
        self.browser_init_ms = (t3 - t0) * 1000
        self.rec.emit("browser_initialized", browser_init_ms=round(self.browser_init_ms, 1),
                      breakdown_ms={k: round(v, 1) for k, v in self.init_breakdown_ms.items()},
                      headless=self.headless, channel=self.channel or "chromium")
        t4 = time.perf_counter()
        await self._page.goto(self.base_url, wait_until="domcontentloaded", timeout=60_000)
        self.initial_goto_ms = (time.perf_counter() - t4) * 1000
        self.rec.emit("base_url_loaded", goto_ms=round(self.initial_goto_ms, 1), path=safe_path(self._page.url))

    def _on_disconnected(self, *_args) -> None:
        self._disconnected = True
        self.rec.emit("browser_disconnected_event")

    async def wait_for_manual_login(self, *, timeout_s: float = 900, poll_s: float = 2.0,
                                    stable_polls: int = 2) -> AuthCheck:
        """Wait while a PERSON signs in (password, MFA, CAPTCHA are theirs). Nothing is typed
        or clicked here. Success needs ``stable_polls`` consecutive AUTHENTICATED checks
        (the home page draws progressively)."""
        t0 = time.perf_counter()
        self.rec.emit("login_wait_started", timeout_s=timeout_s)
        print("Sign in to eCW in the browser window yourself (complete any MFA/CAPTCHA). "
              "Nothing is automated. Waiting...", flush=True)
        streak = 0
        last: AuthCheck | None = None
        while time.perf_counter() - t0 < timeout_s:
            last = await self.ensure_authenticated(record=False)
            if last.status is AuthStatus.CHALLENGE and not self.challenge_seen:
                self.challenge_seen = True
                self.rec.emit("challenge_seen_during_login")
            if last.status in (AuthStatus.BROWSER_DISCONNECTED, AuthStatus.PAGE_CLOSED):
                raise SessionNotAuthenticated(last.status, "closed before login completed")
            streak = streak + 1 if last.ok else 0
            if streak >= stable_polls:
                self.manual_login_wait_s = time.perf_counter() - t0
                self.authenticated_utc = utcnow()
                self.first_auth_check_ms = last.duration_ms
                self.rec.emit("authenticated", manual_login_wait_s=round(self.manual_login_wait_s, 1),
                              auth_check_ms=round(last.duration_ms, 1), path=last.path,
                              note="wait time includes the human's login time")
                return last
            await asyncio.sleep(poll_s)
        raise LoginTimeout(f"not authenticated after {timeout_s:.0f}s (last status "
                           f"{last.status.value if last else 'none'})")

    async def close(self) -> None:
        """Close once, at service shutdown (never between polls)."""
        try:
            if self._browser is not None and self._browser.is_connected():
                await asyncio.wait_for(self._browser.close(), 15)
        except Exception as exc:  # cleanup must not mask the real outcome
            self.rec.emit("browser_close_failed", error=type(exc).__name__)
        finally:
            if self._pw is not None:
                try:
                    await self._pw.stop()
                except Exception:  # noqa: BLE001
                    pass
            self._browser = self._context = self._page = self._pw = None

    # ------------------------------------------------------------------ checks
    async def ensure_authenticated(self, *, record: bool = False) -> AuthCheck:
        """Read-only validity check. No login, no navigation, no click, no request.
        Never raises for an unhealthy session: the status says what is wrong."""
        async with self._lock:
            started = utcnow()
            t0 = time.perf_counter()
            status, reason, snap, inspected = await self._check()
            chk = AuthCheck(status, reason, started, (time.perf_counter() - t0) * 1000,
                            snap.path, snap.frames, snap.password_visible, dict(snap.indicator_hits), inspected)
            self.last_check = chk
            if record:
                self.rec.emit("auth_check", **chk.to_dict())
            return chk

    async def authenticated_page(self) -> Page:
        """The hand-off point for a scheduling module: verifies, then returns the Page."""
        chk = await self.ensure_authenticated()
        if not chk.ok:
            raise SessionNotAuthenticated(chk.status, chk.reason)
        assert self._page is not None
        return self._page

    async def _check(self) -> tuple[AuthStatus, str, Snapshot, bool]:
        empty = Snapshot()
        if self._browser is None or self._page is None:
            return AuthStatus.NOT_STARTED, "not_started", empty, False
        if self._disconnected or not self._browser.is_connected():
            return AuthStatus.BROWSER_DISCONNECTED, "browser_not_connected", empty, False
        if self._page_closed or self._page.is_closed():
            # Deliberately NOT adopting another tab: report it, let a human/service decide.
            return AuthStatus.PAGE_CLOSED, "page_closed", empty, False
        try:
            return await asyncio.wait_for(self._inspect(), self.check_timeout_s)
        except Exception as exc:  # noqa: BLE001 - timeout, target closed, navigation in flight
            if self._disconnected or not self._browser.is_connected():
                return AuthStatus.BROWSER_DISCONNECTED, "disconnected_during_check", empty, False
            if self._page.is_closed():
                return AuthStatus.PAGE_CLOSED, "closed_during_check", empty, False
            return AuthStatus.CHECK_ERROR, f"{type(exc).__name__}", empty, False

    async def _inspect(self) -> tuple[AuthStatus, str, Snapshot, bool]:
        page = self._page
        assert page is not None
        url = page.url                                   # property: no I/O
        snap = Snapshot(path=safe_path(url), host=host_of(url))
        snap.on_base_host = snap.host == self.base_host
        frames = list(page.frames)
        snap.frames = len(frames)
        snap.indicator_hits = {s: 0 for s in self.indicators}
        for fr in frames:
            try:
                snap.password_visible += await fr.locator("input[type=password]:visible").count()
                for s in self.indicators:
                    snap.indicator_hits[s] += await fr.locator(s).count()
            except Exception:  # noqa: BLE001 - frame detached mid-check
                continue
        status, reason = decide(snap)
        inspected = False
        if status in (AuthStatus.INDICATOR_MISSING, AuthStatus.NOT_ON_APP):
            # Indicator absent: look for an MFA / CAPTCHA screen. Text stays in memory.
            try:
                text = await page.locator("body").inner_text(timeout=3000)
                inspected = True
                status, reason = decide(snap, classify_auth_text(text))
            except Exception:  # noqa: BLE001
                pass
        return status, reason, snap, inspected

    # --------------------------------------------------------------- reporting
    def measurements(self) -> dict:
        return {"started_utc": self.started_utc, "browser_init_ms": _r(self.browser_init_ms),
                "init_breakdown_ms": {k: _r(v) for k, v in self.init_breakdown_ms.items()},
                "initial_goto_ms": _r(self.initial_goto_ms), "authenticated_utc": self.authenticated_utc,
                "manual_login_wait_s_includes_human_time": _r(self.manual_login_wait_s),
                "first_auth_check_ms": _r(self.first_auth_check_ms), "challenge_seen": self.challenge_seen}


def _r(v):
    return None if v is None else round(v, 1)
