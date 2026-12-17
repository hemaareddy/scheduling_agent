"""Step 1 (exploration): refresh with ALL facilities, revalidate, select facility, click the 11:00 slot,
record whether any non-GET request fires, snapshot the opened form. No Save/OK. No patient fields read."""
import sys, pathlib, json, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from datetime import date, datetime
from zoneinfo import ZoneInfo
from attach import session
from ecw_scheduling import workflow as w
from ecw_scheduling.test_request import load
from ecw_scheduling.schedule_reader import read_events, read_work_hours
from ecw_scheduling.availability import Work, Occupied, local_interval, compute_available, candidate_slots
R = load("test_data/test_appointment.json"); TZ = ZoneInfo("America/Chicago"); T = {}
with session("step1") as (pg, snap):
    t = time.perf_counter()
    w.select_facilities(pg, None); w.select_date(pg, R.date.isoformat()); w.refresh_schedule(pg)
    ev = read_events(pg); wh = read_work_hours(pg); T["refresh_and_extract_s"] = round(time.perf_counter() - t, 2)
    wh = [x for x in wh if x.provider_id == R.provider_id]
    work = [Work(local_interval(R.date, x.start, x.end, TZ), x.facility_id, x.free) for x in wh]
    occ = [Occupied(local_interval(R.date, e.start, e.end, TZ), e.event_type, e.facility_id) for e in ev if e.date == R.date.isoformat() and e.start and e.end]
    res = compute_available(work, occ, now=datetime.now(TZ), synthetic=True)
    sl = candidate_slots(res.available.get(R.facility_id, []), duration_min=R.duration_minutes, step_min=5, tz=TZ)
    starts = [s.start.astimezone(TZ).strftime("%H:%M") for s in sl]
    print("events(all facilities):", len(occ), "| 11:00 still a candidate:", R.start_time in starts, "| provider(s) in workHours:", sorted({x.provider_id for x in wh}))
    if R.start_time not in starts:
        print("ABORT: slot no longer a candidate"); sys.exit(2)
    print("facility ->", w.select_facilities(pg, [int(R.facility_id)])); w.refresh_schedule(pg)
    print("date:", w.get_displayed_date(pg), "| provider box:", w.current_provider_text(pg))
    reqs = []
    pg.on("request", lambda r: reqs.append((r.method, r.url.split("?")[0].split("/")[-1])) if r.method != "GET" else None)
    hh = R.start_time.replace(":", "") + "00"
    pg.locator(f'th.axisTime[class^="{hh}"]').first.scroll_into_view_if_needed()
    box = pg.locator(f'th.axisTime[class^="{hh}"]').first.bounding_box()
    col = pg.locator("td.fc-col0").first.bounding_box()
    print("axis y", round(box["y"]), "col x", round(col["x"]), "w", round(col["width"]))
    t = time.perf_counter()
    pg.mouse.click(col["x"] + col["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_timeout(2500); T["click_to_settle_s"] = round(time.perf_counter() - t, 2)
    print("non-GET requests after click:", reqs, "| frames:", [f.url.split("?")[0][-50:] for f in pg.frames])
    print("snap:", snap("form-opened-by-slot-click")); print(T)
