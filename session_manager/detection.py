"""Pure authentication-state detection (no Playwright calls, unit-testable).

Concepts reused (re-implemented here; nothing is imported from the existing
automations):
  * ecw-extractor ``cli/ecwSession.ts``: authenticated = application path under
    /mobiledoc/ that is not a login/sso path, NO password field, AND the
    authenticated-home element ``#jellybean-panelLink4`` present in the page or
    any frame. The URL alone is not proof (SSO/MFA screens also live under
    /mobiledoc/).
  * rmd_automation ``auth.py``: keyword classification of page text into
    VERIFICATION (MFA / CAPTCHA / security image) or INVALID credentials.
    The keyword lists are heuristics; they were never verified against live eCW.

NOTHING here logs page text, URLs with query strings/fragments, or values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from urllib.parse import urlparse


class AuthStatus(str, Enum):
    AUTHENTICATED = "AUTHENTICATED"
    # On an app path, no login/password/challenge signal, but the indicator is absent.
    # Ambiguous (e.g. a screen without the jellybean menu): NOT treated as expiry.
    INDICATOR_MISSING = "INDICATOR_MISSING"
    LOGIN_REDIRECT = "LOGIN_REDIRECT"
    CHALLENGE = "CHALLENGE"            # MFA / CAPTCHA / security-image text seen
    NOT_ON_APP = "NOT_ON_APP"          # blank page / other host / non-app path
    BROWSER_DISCONNECTED = "BROWSER_DISCONNECTED"
    PAGE_CLOSED = "PAGE_CLOSED"
    CHECK_ERROR = "CHECK_ERROR"        # the check itself failed or timed out
    NOT_STARTED = "NOT_STARTED"


# Statuses after which the existing session cannot be continued without a human.
TERMINAL = frozenset({AuthStatus.LOGIN_REDIRECT, AuthStatus.CHALLENGE,
                      AuthStatus.BROWSER_DISCONNECTED, AuthStatus.PAGE_CLOSED})

# From ecwSession.ts AUTH_INDICATOR (left jellybean menu). The rmd_automation login
# waits for #jellybean-panelLink33 (dashboard) instead. Whether either is present on
# the SCHEDULING screen is UNVERIFIED: use `cli probe` against live eCW, then pass
# the verified selector(s) with --indicator.
DEFAULT_INDICATORS: tuple[str, ...] = ("#jellybean-panelLink4",)

_LOGIN_PATH = re.compile(r"login|signin|sso", re.I)
_VERIFICATION = re.compile(
    r"security image|verify your (identity|security|account)|verification code|"
    r"one[- ]time (code|passcode|password)|two[- ]factor|2-step|multi[- ]factor|"
    r"\bmfa\b|authenticator|captcha|i am not a robot|not a robot|"
    r"confirm it'?s you|additional verification", re.I)
_INVALID = re.compile(
    r"invalid (user|username|password|credentials|login)|incorrect (user|username|"
    r"password|credentials)|wrong password|authentication failed|"
    r"account (is )?(locked|disabled|suspended)|too many (failed )?attempts|"
    r"user (not found|does not exist)", re.I)


def classify_auth_text(text: str | None) -> str | None:
    """'VERIFICATION', 'INVALID' or None. The text is never stored or logged."""
    if not text:
        return None
    if _VERIFICATION.search(text):
        return "VERIFICATION"
    if _INVALID.search(text):
        return "INVALID"
    return None


def safe_path(url: str) -> str:
    """Path only: no query string, no fragment (either can carry record ids);
    long hex runs and digit runs are masked."""
    try:
        p = urlparse(url).path or "/"
    except ValueError:
        return "(unparseable)"
    p = re.sub(r"[0-9a-f]{8,}", "#", p, flags=re.I)
    return re.sub(r"\d{4,}", "#", p)


def host_of(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def is_app_path(path: str) -> bool:
    return path.startswith("/mobiledoc/") and not _LOGIN_PATH.search(path)


@dataclass
class Snapshot:
    """Value-free facts read from the page (counts, a path and a hostname only)."""
    path: str = "?"
    host: str = ""
    on_base_host: bool = False
    frames: int = 0
    password_visible: int = 0
    indicator_hits: dict[str, int] = field(default_factory=dict)

    @property
    def indicator_total(self) -> int:
        return sum(self.indicator_hits.values())


def decide(s: Snapshot, challenge: str | None = None) -> tuple[AuthStatus, str]:
    """Map a snapshot (+ optional page-text verdict) to (status, reason).

    Order matters: hard negatives first, then the positive indicator, then the
    ambiguous cases. ``challenge`` is only needed when the indicator is absent
    (callers read the page text lazily).
    """
    on_app = s.on_base_host and is_app_path(s.path)
    if s.on_base_host and _LOGIN_PATH.search(s.path):
        return AuthStatus.LOGIN_REDIRECT, "login_path"
    if s.password_visible > 0:
        return AuthStatus.LOGIN_REDIRECT, "password_field_visible"
    if on_app and s.indicator_total > 0:
        return AuthStatus.AUTHENTICATED, "indicator_present"
    if challenge == "VERIFICATION":
        return AuthStatus.CHALLENGE, "verification_text"
    if challenge == "INVALID":
        return AuthStatus.LOGIN_REDIRECT, "login_error_text"
    if on_app:
        return AuthStatus.INDICATOR_MISSING, "app_path_without_indicator"
    return AuthStatus.NOT_ON_APP, "not_an_app_path"
