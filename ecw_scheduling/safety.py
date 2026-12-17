"""Write guard + log scrubbing. Appointment writes are OFF by default."""
import os, re


class WritesDisabled(RuntimeError):
    pass


def writes_enabled() -> bool:
    return os.getenv("ALLOW_APPOINTMENT_WRITES", "0") == "1"


def require_writes(confirm: bool) -> None:
    if not (writes_enabled() and confirm):
        raise WritesDisabled(
            "Appointment save blocked: needs ALLOW_APPOINTMENT_WRITES=1 AND confirm=True."
        )


_DOB = re.compile(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b")


def scrub(text: str) -> str:
    """Mask dates of birth etc. before logging. Never log patient names."""
    return _DOB.sub("[date]", text or "")
