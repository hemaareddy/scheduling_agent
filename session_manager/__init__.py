"""Independent eCW browser-session management (Phase 1). No scheduling logic."""
from .detection import AuthStatus, DEFAULT_INDICATORS, TERMINAL
from .manager import AuthCheck, LoginTimeout, SessionManager, SessionNotAuthenticated

__all__ = ["AuthStatus", "AuthCheck", "DEFAULT_INDICATORS", "LoginTimeout", "SessionManager",
           "SessionNotAuthenticated", "TERMINAL"]
