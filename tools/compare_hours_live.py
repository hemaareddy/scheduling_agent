"""READ-ONLY: eCW vs PTO working hours + 3 availability approaches for one provider/date. No forms, no patients, no writes.
Usage: compare_hours_live.py <ecw provider search text> <pto_provider_id> <YYYY-MM-DD> [pto_loc=ecw_fac ...]   (mapping is PROPOSED, not persisted)"""
import sys, time, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from datetime import date, datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from ecw_scheduling import workflow as w
from ecw_scheduling.pto_api import PtoClient
from ecw_scheduling.schedule_reader import read_events, read_work_hours
from ecw_scheduling.availability import Work, Occupied, local_interval, merge
from ecw_scheduling.hours_compare import pto_rows_to_work, compare_work, compare_approaches
q, pid, iso = sys.argv[1], int(sys.argv[2]), sys.argv[3]
lmap = {int(a.split("=")[0]): a.split("=")[1] for a in sys.argv[4:]}
D = date.fromisoformat(iso); TZ = ZoneInfo("America/Chicago"); T = {}
hm = lambda L: [(x.start.astimezone(TZ).strftime("%H:%M"), x.end.astimezone(TZ).strftime("%H:%M")) for x in L]
def timed(k, f):
    t = time.perf_counter(); r = f(); T[k] = round(time.perf_counter() - t, 2); return r
with sync_playwright() as p:
    pg = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[-1]
    pg.locator("#myprovider-lookupIpt1:visible").wait_for(state="visible", timeout=90000)
    m = w.list_provider_matches(pg, q); print("eCW provider matches:", m)
    timed("ecw_select_provider", lambda: w.select_provider(pg, q))
    timed("ecw_all_facilities", lambda: w.select_facilities(pg, None))
    timed("ecw_select_date", lambda: w.select_date(pg, iso)); timed("ecw_refresh", lambda: w.refresh_schedule(pg))
    ev = timed("ecw_extract_events", lambda: read_events(pg)); wh = timed("ecw_extract_hours", lambda: read_work_hours(pg))
    facs = w.list_facilities(pg); print("current provider:", w.current_provider_text(pg))
print("eCW work rows:", [(x.provider_id, x.facility_id, x.facility_name, x.start, x.end, x.free) for x in wh])
ecw_pids = sorted({x.provider_id for x in wh}); print("eCW provider ids in hours:", ecw_pids)
ecw_work = [Work(local_interval(D, x.start, x.end, TZ), x.facility_id, x.free) for x in wh]
evd = [e for e in ev if e.date == iso and e.start and e.end]
occ = [Occupied(local_interval(D, e.start, e.end, TZ), e.event_type, e.facility_id) for e in evd]
print("eCW events:", len(evd), "booked", sum(o.kind == "booked" for o in occ), "blocked", sum(o.kind == "blocked" for o in occ),
      "other", sum(o.kind not in ("booked", "blocked") for o in occ), "facilities", sorted({o.facility_id for o in occ}))
c = PtoClient()
rows = timed("pto_availability", lambda: c.get("provider-availability", start_date=iso, end_date=iso, provider_id=pid, include_unscheduled="true", page_size=500))
rows2 = timed("pto_changes", lambda: c.get("provider-availability/changes", provider_id=pid, start_date=iso, end_date=iso, page_size=100))
(pathlib.Path(__file__).resolve().parents[1] / "test_data/pto/compare_rows.json").write_text(json.dumps(rows, indent=1))
print("PTO rows for provider:", [(r["location_id"], r["schedule_status"], [(s["start_time"], s["end_time"]) for s in r["shifts"]], r["location_source"], r["data_flags"], len(r["pto"]), len(r["other_leave_requests"])) for r in rows["results"]])
print("PTO change events for provider/date:", len(rows2["results"]))
pto_work, notes = pto_rows_to_work(rows["results"], provider_id=pid, day=D, location_map=lmap); print("notes:", notes)
cmp = compare_work(ecw_work, pto_work)
print("\n== WORKING HOURS ==  verdict:", cmp["verdict"], "| issues:", cmp["issues"])
print("eCW total min", cmp["ecw_total_min"], "| PTO total min", cmp["pto_total_min"], "| matching min", cmp["matching_min"])
for f, v in cmp["per_facility"].items():
    print(f" fac {f}: matching {hm(v['matching'])} | eCW-only {hm(v['ecw_only'])} | PTO-only {hm(v['pto_only'])}")
print(" facility mismatch (same time, different facility):", hm(cmp["facility_mismatch"]))
now = datetime.now(TZ)
t0 = time.perf_counter(); r = compare_approaches(ecw_work, pto_work, occ, now=now, tz=TZ, duration_min=20, step_min=5); T["calc"] = round(time.perf_counter() - t0, 4)
print("\n== AVAILABILITY (20 min, 5-min step, lead 0, tz America/Chicago, same occupied set across ALL facilities) ==")
for k in "ABC":
    a = r[k]
    if a is None: print(k, "not computable (no PTO or no intersection)"); continue
    print(f"{a.name}: status {a.status} working {a.working_min:.0f} | occupied-in-work {a.occupied_in_work_min:.0f} | remaining {a.remaining_min:.0f} | starts {len(a.start_set())} | reasons {a.reasons}")
    for f, v in a.free.items(): print(f"   fac {f} free {hm(v)}")
print("starts common A&B:", len(r["A_and_B"]), "| A-only:", len(r["A_only"]), "| B-only:", len(r["B_only"]), "| A&C:", len(r["A_and_C"]))
if r["A_only"]: print(" A-only first/last:", sorted(x.astimezone(TZ).strftime("%H:%M") for x in r["A_only"])[::6])
if r["B_only"]: print(" B-only sample:", sorted(x.astimezone(TZ).strftime("%H:%M") for x in r["B_only"])[::6])
print("timings:", T)
