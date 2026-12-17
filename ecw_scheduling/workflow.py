"""Reusable scheduling steps. Every function takes an existing Playwright `page`
(so it can run on a persistent session) and dynamic inputs - nothing hardcoded.

STATUS: skeleton. Steps that depend on unrecorded UI behaviour raise
NotImplementedError / SelectorNotRecorded rather than guessing. Fill in from
docs/field_mapping.md after each recording stage is verified.
"""
from dataclasses import dataclass, field
from typing import Optional
from . import locators as L
from .safety import require_writes

DEFAULT_TIMEOUT_MS = 15_000


@dataclass
class Slot:
    provider: str
    facility: str
    date: str
    start_time: str
    raw_locator_hint: Optional[str] = None  # filled once slot DOM is recorded


@dataclass
class AppointmentRequest:
    provider: str
    facility: str
    date: str                 # format TBD from recording
    start_time: str
    patient_query: str        # approved test patient only
    visit_type: str
    visit_reason: str
    expected_duration_min: Optional[int] = None


_LOADERS = ("#dvLoading", "#dvApptLoader", "#extraction-loader-resource-schedule")


def wait_idle(page, timeout=DEFAULT_TIMEOUT_MS):
    """Condition-based: wait until every verified loader is hidden/absent."""
    page.wait_for_function(
        "(sels)=>sels.every(s=>{const d=document.querySelector(s);"
        "return !d || getComputedStyle(d).display==='none' || d.offsetWidth===0})",
        arg=list(_LOADERS), timeout=timeout)


def navigate_to_scheduler(page):
    """Stage 1: only verifies the scheduler is loaded (already-authenticated page).
    Navigation from other screens not recorded yet."""
    if "resourceSchedule.jsp" not in page.url:
        raise NotImplementedError("Navigation from other screens not yet recorded")
    L.locate(page, "scheduler_ready").wait_for(state="attached", timeout=DEFAULT_TIMEOUT_MS)
    wait_idle(page)


def get_displayed_date(page) -> str:
    """Date text shown in the grid header, e.g. 'December 14,2026' (found by text pattern)."""
    return page.evaluate(
        "()=>{const e=[...document.querySelectorAll('span,td,th')].find(s=>/^(January|February|March|April|May|June|July|August|September|October|November|December) \\d+,\\d{4}$/.test((s.innerText||'').trim()));return e&&e.innerText.trim()}")


def step_date(page, days: int):
    """Move the displayed date by +/-N days using the verified arrows (no jumps yet)."""
    key = "date_next" if days > 0 else "date_prev"
    for _ in range(abs(days)):
        before = get_displayed_date(page)
        L.locate(page, key).click()
        page.wait_for_function(
            "b=>{const e=[...document.querySelectorAll('span,td,th')].find(s=>/\\d,\\d{4}$/.test((s.innerText||'').trim()));return e&&e.innerText.trim()!==b}",
            arg=before, timeout=DEFAULT_TIMEOUT_MS)
        wait_idle(page)


def select_provider(page, query: str, timeout=30_000):
    """Type-ahead (verified): typing fires fetch-providers; options are li under
    #resourceScheduleMyProviderClass. Selecting RELOADS the whole schedule page (~3.7 s).
    `query` must match exactly one option, else raises (never guesses)."""
    inp = page.locator("#myprovider-lookupIpt1:visible")
    inp.click(); inp.press("Control+A"); inp.press_sequentially(query, delay=50)
    opts = page.locator("#resourceScheduleMyProviderClass li.ng-scope").filter(has_text=query)
    opts.first.wait_for(state="visible", timeout=timeout)
    n = opts.count()
    if n != 1:
        raise ValueError(f"provider query matched {n} options; refine it")
    with page.expect_response(lambda r: "resourceSchedule.jsp" in r.url, timeout=timeout):
        opts.first.click()
    page.wait_for_selector("#calendar", timeout=timeout)
    wait_idle(page, timeout)


def select_facilities(page, facility_ids=None):
    """Facility multiselect (jQuery multiple-select). ids are the checkbox values (0=All row,
    2..18 = eCW facility ids). None = restore 'All selected'.
    changing it sends no request; it takes effect on the NEXT refresh_schedule(), which then filters
    BOTH events and working hours by facility (verified: [10]->0 events, [11]->3 events)."""
    btn = page.locator("div.facilityDiv button.ms-choice:visible").first
    drop = page.locator("div.facilityDiv .ms-drop")
    if not drop.is_visible():
        btn.click(); drop.wait_for(state="visible")
    if facility_ids is None:
        if btn.inner_text().strip() != "All selected":
            drop.locator("li.ms-select-all label").click()
            if btn.inner_text().strip() != "All selected":
                drop.locator("li.ms-select-all label").click()
    else:
        want = {str(i) for i in facility_ids}
        # click checkbox inputs by value inside the page (the list scrolls; labels can be off-screen)
        page.evaluate("""(want)=>{ for (const cb of document.querySelectorAll('div.facilityDiv .ms-drop ul > li:not(.ms-select-all) input[type=checkbox]')) {
            // the 'All' row (value 0) must be UNticked for a specific selection, else it shows everything
            if (cb.checked !== want.includes(cb.value)) cb.click(); } }""", sorted(want))
    btn.click(); drop.wait_for(state="hidden")
    return btn.inner_text().strip()


def select_date(page, iso_date: str):
    """Direct date selection via the mini-calendar cell td.fc-day[data-date] (verified).
    Rolls the mini-calendar by month if the date is not shown (month roll UNVERIFIED if it fails)."""
    cell = page.locator(f'td.fc-day[data-date="{iso_date}"]')
    for _ in range(24):
        if cell.count():
            break
        cur = page.locator("td.fc-day[data-date]").first.get_attribute("data-date")
        key = "next" if iso_date > cur else "prev"
        page.locator(f"span.fc-button-{key}").last.click()
        page.wait_for_timeout(150)
    else:
        raise RuntimeError("date not reachable in mini-calendar")
    cell.first.click()
    page.wait_for_function("d=>{const e=document.querySelector(`td.fc-day[data-date=\"${d}\"]`);return !!e}", arg=iso_date)
    wait_idle(page)


def refresh_schedule(page):
    """Click the scheduler's own refresh and wait for the reload (POST getEncountersJson.jsp)."""
    with page.expect_response(lambda r: "getEncountersJson.jsp" in r.url, timeout=DEFAULT_TIMEOUT_MS):
        L.locate(page, "refresh_button").click()
    wait_idle(page)


def set_slot_duration(page, minutes: int):
    """Display granularity only (verified: no network request)."""
    L.locate(page, "slot_duration_select").select_option(str(minutes))


_GRID_JS = r"""() => {
  const axis = [...document.querySelectorAll('th.axisTime')].filter(t => t.getBoundingClientRect().x < 200);
  const rows = axis.map(t => ({t: t.className.split(/\s+/)[0], y: t.getBoundingClientRect().y, h: t.getBoundingClientRect().height}));
  const hm = t => `${t.slice(0,2)}:${t.slice(2,4)}`;
  const kind = e => e.classList.contains('blocked') ? 'blocked' : e.classList.contains('encounter') ? 'booked' : 'other';
  const events = [...document.querySelectorAll('.fc-event-vert, .fc-event:not(.fc-event-hori)')].map(e => {
    const r = e.getBoundingClientRect();
    const row = rows.find(a => r.y >= a.y - 1 && r.y < a.y + a.h - 1);
    const slotH = rows.length ? rows[0].h : 0;
    return {kind: kind(e), start: row ? hm(row.t) : null, height_px: Math.round(r.height), slot_px: Math.round(slotH),
            slots: slotH ? Math.round(r.height / slotH) : null};   // NO text read: patient names stay untouched
  });
  return {slot_minutes: rows.length > 1 ? (parseInt(rows[1].t.slice(2,4)) - parseInt(rows[0].t.slice(2,4)) + 60) % 60 : null, rows: rows.length, events};
}"""


def read_schedule(page) -> dict:
    """Structure-only read: event kind/start/size from geometry. Never reads event text.
    start/duration are INFERRED from layout and still unverified against the UI."""
    wait_idle(page)
    return page.evaluate(_GRID_JS)


def extract_available_slots(page) -> list[Slot]:
    raise NotImplementedError("Bookability of empty cells (and the cyan/grey regions) not yet established")


def select_slot(page, slot: Slot):
    raise NotImplementedError("Stage 2")


def search_and_verify_patient(page, query: str, expected: dict):
    """expected: identifiers to confirm (e.g. DOB) - compared in memory, never logged."""
    raise NotImplementedError


def select_visit_type(page, visit_type: str) -> Optional[int]:
    """Should return duration after selection, once we confirm whether it changes."""
    raise NotImplementedError


def enter_visit_reason(page, reason: str):
    L.locate(page, "visit_reason_input").fill(reason)


def check_insurance(page) -> dict:
    """Read-only. Never edits insurance."""
    raise NotImplementedError


def validate_form(page, req: AppointmentRequest) -> list[str]:
    """Return list of problems; empty = ready. Mandatory fields TBD from recording."""
    raise NotImplementedError


def save_appointment(page, *, confirm: bool = False):
    require_writes(confirm)          # disabled by default
    L.locate(page, "save_button").click()


def verify_appointment_created(page, req: AppointmentRequest) -> bool:
    raise NotImplementedError


def list_facilities(page):
    """Read-only: {facility_id: label} from the facility multiselect (opens and closes it; no selection change)."""
    btn = page.locator("div.facilityDiv button.ms-choice:visible").first
    drop = page.locator("div.facilityDiv .ms-drop")
    opened = not drop.is_visible()
    if opened:
        btn.click(); drop.wait_for(state="visible")
    out = page.evaluate("""()=>Object.fromEntries([...document.querySelectorAll('div.facilityDiv .ms-drop ul > li:not(.ms-select-all)')]
        .filter(li=>li.querySelector('input'))
        .map(li=>[li.querySelector('input').value, li.innerText.trim()]))""")
    if opened:
        btn.click(); drop.wait_for(state="hidden")
    return out


def current_provider_text(page):
    """Read-only: text of the provider box (the currently loaded provider)."""
    return page.locator("#myprovider-lookupIpt1:visible").input_value().strip()


def list_provider_matches(page, query: str, timeout=15_000):
    """Read-only: type `query` and return the option texts WITHOUT selecting any (no reload).
    Leaves the typed text in the box; restore with restore_provider_text()."""
    inp = page.locator("#myprovider-lookupIpt1:visible")
    inp.click(); inp.press("Control+A"); inp.press_sequentially(query, delay=50)
    opts = page.locator("#resourceScheduleMyProviderClass li.ng-scope")
    opts.first.wait_for(state="visible", timeout=timeout)
    page.wait_for_timeout(800)
    return [" | ".join(t.split("\n")[:2]).strip() for t in opts.all_inner_texts()]
