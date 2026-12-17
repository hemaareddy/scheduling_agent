"""Phase 2 dry run (read-only): eCW working hours + booked/blocked -> candidate slots.
Output is DEVELOPMENT EVIDENCE ONLY: engine is run with synthetic=True so it can never authorise a booking
(status/block semantics and extra eCW restrictions are unresolved). No patient fields are read."""
import sys, time, pathlib, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from datetime import date, datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from ecw_scheduling import workflow as w
from ecw_scheduling.schedule_reader import read_events, read_work_hours
from ecw_scheduling.availability import (Work, Occupied, local_interval, compute_available, candidate_slots)

iso = sys.argv[1] if len(sys.argv) > 1 else "2026-12-21"
dur = int(sys.argv[2]) if len(sys.argv) > 2 else 20
step = int(sys.argv[3]) if len(sys.argv) > 3 else 5
TZ = ZoneInfo("America/Chicago")            # ASSUMPTION: eCW shows facility-local wall time (unverified)
T = {}
def timed(k, f):
    t = time.perf_counter(); r = f(); T[k] = round(time.perf_counter() - t, 3); return r

with sync_playwright() as p:
    page = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[0]
    timed("select_date_s", lambda: w.select_date(page, iso))
    timed("refresh_schedule_s", lambda: w.refresh_schedule(page))
    ev = timed("extract_events_s", lambda: read_events(page)); wh = read_work_hours(page)
d = date.fromisoformat(iso)
t0 = time.perf_counter()
work = [Work(local_interval(d, x.start, x.end, TZ), x.facility_id, x.free) for x in wh]
occ = [Occupied(local_interval(d, e.start, e.end, TZ), e.event_type, e.facility_id) for e in ev if e.start and e.end]
res = compute_available(work, occ, now=datetime.now(TZ), synthetic=True)
slots = {f: candidate_slots(v, duration_min=dur, step_min=step, tz=TZ) for f, v in res.available.items()}
T["calculation_s"] = round(time.perf_counter() - t0, 4)
f = lambda L: [(x.start.astimezone(TZ).strftime("%H:%M"), x.end.astimezone(TZ).strftime("%H:%M")) for x in L]
print(json.dumps({"date": iso, "provider_ids": sorted({x.provider_id for x in wh}), "facility_ids": sorted({x.facility_id for x in wh}),
  "working": f([x.interval for x in work]), "booked": f([o.interval for o in occ if o.kind == "booked"]),
  "blocked": f([o.interval for o in occ if o.kind == "blocked"]), "working_min": res.working_minutes,
  "occupied_in_work_min": res.occupied_minutes_in_work, "remaining": {k: f(v) for k, v in res.available.items()},
  f"candidate_slots_{dur}min_step{step}": {k: len(v) for k, v in slots.items()}, "status": res.status,
  "authorizes_booking": res.authorizes_booking, "timings": T}, indent=1))
