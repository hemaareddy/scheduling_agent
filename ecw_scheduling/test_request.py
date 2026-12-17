"""Load and validate a test appointment request. No browser, no network.
Never logs patient fields; summary() masks them."""
import json, re
from dataclasses import dataclass
from datetime import date

class InvalidRequest(ValueError):
    pass

@dataclass(frozen=True)
class TestRequest:
    request_id: str
    patient_name: str
    account_number: str
    dob: date
    patient_type: str
    facility_id: str
    provider_id: str
    date: date
    start_time: str | None      # "HH:MM" or None until confirmed
    duration_minutes: int
    visit_type: str
    visit_reason: str
    allow_save: bool

    def summary(self) -> dict:
        return {"request_id": self.request_id, "patient": "<masked>", "facility_id": self.facility_id,
                "provider_id": self.provider_id, "date": self.date.isoformat(), "start_time": self.start_time,
                "duration_minutes": self.duration_minutes, "visit_type": self.visit_type,
                "visit_reason": self.visit_reason, "allow_save": self.allow_save}

def _req(d, k):
    v = d.get(k)
    if v in (None, ""):
        raise InvalidRequest(f"missing required field: {k}")
    return v

def load(path) -> TestRequest:
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    p, a = raw.get("patient") or {}, raw.get("appointment") or {}
    try:
        dob, day = date.fromisoformat(_req(p, "dob")), date.fromisoformat(_req(a, "date"))
    except ValueError as e:
        raise InvalidRequest(f"bad date: {e}")
    st = a.get("start_time")
    if st is not None and not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", st):
        raise InvalidRequest("start_time must be HH:MM or null")
    dur = _req(a, "duration_minutes")
    if not isinstance(dur, int) or dur <= 0:
        raise InvalidRequest("duration_minutes must be a positive integer")
    if raw.get("allow_save") is not False:
        raise InvalidRequest("allow_save must be explicitly false at this stage")
    return TestRequest(_req(raw, "request_id"), _req(p, "name"), str(_req(p, "account_number")), dob,
                       _req(p, "patient_type"), str(_req(a, "facility_id")), str(_req(a, "provider_id")), day, st,
                       dur, _req(a, "visit_type"), _req(a, "visit_reason"), False)
