"""Read booked/blocked intervals from the eCW Resource Schedule via FullCalendar's own
event data (jQuery('#calendar').fullCalendar('clientEvents')), NOT from pixels.

PRIVACY: the whitelist below is applied INSIDE the page; patient fields (name, DOB,
phone, email, reason, ...) are never copied out. Do not add fields without review.
Times are the wall-clock values eCW displays (browser-local components, no tz shift)."""
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from typing import Optional

WHITELIST = ("start", "end", "allDay", "status", "pStatus", "blockType", "facilityId",
             "facilityName", "doctorId", "encType")

_JS = r"""(wl) => {
  const $j = window.jQuery || window.$; const cal = $j && $j('#calendar');
  if (!cal || !cal.fullCalendar) return {error: 'fullCalendar unavailable'};
  const f = d => (d && d.format) ? d.format('YYYY-MM-DDTHH:mm:ss') : null;   // moment-like objects (verified)
  return {events: cal.fullCalendar('clientEvents').map(e => { const o = {};
    for (const k of wl) { if (!(k in e) || e[k] === null) continue; o[k] = (k === 'start' || k === 'end') ? f(e[k]) : e[k]; } return o; })};
}"""


@dataclass
class ScheduleEvent:
    date: str
    start: Optional[str]            # HH:MM (displayed wall clock)
    end: Optional[str]
    event_type: str                 # booked | blocked | other  (from className; see docs)
    status_color: Optional[str]     # raw 'status' value (hex colour in eCW)
    status_code: Optional[str]      # raw 'pStatus' (e.g. PEN); meaning of codes NOT yet mapped
    facility_id: Optional[str]
    facility_name: Optional[str]
    provider_id: Optional[str]
    all_day: bool
    extracted_at: str


def classify(e: dict) -> str:
    """blocked: has blockType (verified on a block event); booked: has pStatus (verified on an
    appointment). className is EMPTY in the event data, so it cannot be used."""
    if "blockType" in e: return "blocked"
    return "booked" if "pStatus" in e else "other"


def read_events(page) -> list[ScheduleEvent]:
    raw = page.evaluate(_JS, list(WHITELIST))
    if "error" in raw:
        raise RuntimeError(raw["error"])
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = []
    for e in raw["events"]:
        s, en = e.get("start"), e.get("end")
        out.append(ScheduleEvent(
            date=(s or "")[:10], start=s[11:16] if s else None, end=en[11:16] if en else None,
            event_type=classify(e), status_color=_s(e.get("status")), status_code=_s(e.get("pStatus")),
            facility_id=_s(e.get("facilityId")), facility_name=e.get("facilityName"),
            provider_id=_s(e.get("doctorId")), all_day=bool(e.get("allDay")), extracted_at=now))
    return out


def _s(v):
    return None if v in (None, "") else str(v)


def to_dicts(events):
    return [asdict(e) for e in events]


_WH_JS = r"""() => { const s = angular.element(document.querySelector('#calendar')).scope();
  const f = d => (d && d.format) ? d.format('YYYY-MM-DDTHH:mm:ss') : d;
  return (s.workHours || []).filter(w => w.resourceId && w.facilityId)
    .map(w => ({resourceId: String(w.resourceId), facilityId: String(w.facilityId), facilityName: w.facilityName,
                free: !!w.free, start: f(w.start), end: f(w.end)})); }"""


@dataclass
class WorkInterval:
    provider_id: str
    facility_id: str
    facility_name: Optional[str]
    date: str
    start: str      # HH:MM
    end: str
    free: bool
    extracted_at: str


def read_work_hours(page) -> list[WorkInterval]:
    """eCW's own working-hours layers (scope.workHours entries that carry resourceId+facilityId).
    This is the source of the cyan layer. Verified on one provider/day only."""
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return [WorkInterval(w["resourceId"], w["facilityId"], w.get("facilityName"), w["start"][:10],
                         w["start"][11:16], w["end"][11:16], w["free"], now) for w in page.evaluate(_WH_JS)]
