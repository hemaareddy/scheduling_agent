"""CONTROLLED MANUAL snapshot run (read-only; no forms, no patients, no writes, no polling).
eCW: provider/all-facilities/date -> events + hours. PTO: GET availability (if a PTO provider is given).
Stores a snapshot in data/availability.db and exports CSVs to exports/.
Usage: snapshot_run.py --ecw-search "DASARI,VIVEKANANDA" --facility 4 --date 2026-12-17 [--pto-provider 15 --loc-map 4=11 --mapping-status PROPOSED_UNAPPROVED]"""
import argparse, sys, time, pathlib
ROOT = pathlib.Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from ecw_scheduling import workflow as w
from ecw_scheduling.pto_api import PtoClient, PtoApiError
from ecw_scheduling.schedule_reader import read_events, read_work_hours
from ecw_scheduling.availability import Work, Occupied, local_interval
from ecw_scheduling.hours_compare import pto_rows_to_work
from ecw_scheduling.provider_mapping import lookup as mapping_lookup
from ecw_scheduling.availability_store import AvailabilityStore, make_snapshot
ap = argparse.ArgumentParser()
ap.add_argument("--ecw-search", required=True); ap.add_argument("--facility", required=True); ap.add_argument("--date", required=True)
ap.add_argument("--pto-provider", type=int); ap.add_argument("--loc-map", nargs="*", default=[]); ap.add_argument("--mapping-status", default="NONE")
ap.add_argument("--duration", type=int, default=20); ap.add_argument("--step", type=int, default=5); ap.add_argument("--db", default=None)
a = ap.parse_args()
TZ = ZoneInfo("America/Chicago"); D = date.fromisoformat(a.date); T = {}
lmap = {int(x.split("=")[0]): x.split("=")[1] for x in a.loc_map}
def timed(k, f):
    t = time.perf_counter(); r = f(); T[k] = round(time.perf_counter() - t, 2); return r
with sync_playwright() as p:
    pg = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[-1]
    pg.locator("#myprovider-lookupIpt1:visible").wait_for(state="visible", timeout=90000)
    if len(w.list_provider_matches(pg, a.ecw_search)) != 1: sys.exit("eCW provider search is not exactly one match - stopping")
    timed("ecw_select_provider", lambda: w.select_provider(pg, a.ecw_search))
    timed("ecw_all_facilities", lambda: w.select_facilities(pg, None))
    timed("ecw_select_date", lambda: w.select_date(pg, a.date)); timed("ecw_refresh", lambda: w.refresh_schedule(pg))
    extracted_at = datetime.now(timezone.utc)
    ev = timed("ecw_extract_events", lambda: read_events(pg)); wh = timed("ecw_extract_hours", lambda: read_work_hours(pg))
    pname = w.current_provider_text(pg); fname = w.list_facilities(pg).get(a.facility)
ecw_work = [Work(local_interval(D, x.start, x.end, TZ), x.facility_id, x.free) for x in wh]
occ = [Occupied(local_interval(D, e.start, e.end, TZ), e.event_type, e.facility_id) for e in ev if e.date == a.date and e.start and e.end]
if a.pto_provider is None and wh:           # approved mapping from config/provider_mapping.json
    m = mapping_lookup(wh[0].provider_id, a.facility)
    if m: a.pto_provider, lmap, a.mapping_status = m[0], m[1], "APPROVED"
c = PtoClient(); pto_work, pto_status, notes, ploc = None, "NO_COUNTERPART_IN_PTO", [], None
try:
    if a.pto_provider is None:
        names = [x["name"] for x in timed("pto_providers", lambda: c.get("providers", page_size=500))["results"]]
        tok = a.ecw_search.split(",")[0].strip().lower()
        if any(tok in n.lower() for n in names): sys.exit("a PTO provider matching the name exists - supply --pto-provider; stopping")
    else:
        rows = timed("pto_availability", lambda: c.get("provider-availability", start_date=a.date, end_date=a.date, provider_id=a.pto_provider, include_unscheduled="true", page_size=500))["results"]
        pto_work, notes = pto_rows_to_work(rows, provider_id=a.pto_provider, day=D, location_map=lmap)
        pto_status = "OK" if pto_work else "NOT_SCHEDULED_OR_UNKNOWN"; ploc = next((r["location_id"] for r in rows if r["shifts"]), None)
        if not pto_work: pto_work = None
except PtoApiError as e: pto_status = f"API_ERROR_{e.status}"; notes.append(str(e))
t0 = time.perf_counter()
snap = make_snapshot(ecw_provider_id=ecw_work[0].facility_id and wh[0].provider_id if wh else "?", provider_name=pname, facility_id=a.facility, facility_name=fname,
    appt_date=D, tz=TZ, extracted_at=extracted_at, ecw_work=ecw_work, occupied=occ, pto_work=pto_work, pto_status=pto_status,
    pto_provider_id=a.pto_provider, pto_location_id=ploc, mapping_status=a.mapping_status if a.pto_provider else "NONE",
    all_facilities_extracted=True, duration_min=a.duration, step_min=a.step, timings=T, notes=notes)
T["calc"] = round(time.perf_counter() - t0, 4)
st = AvailabilityStore(a.db) if a.db else AvailabilityStore()
prev = None
sid, created = st.save_snapshot(snap)
prev = st.previous_complete(sid)
files = st.export_csv(sid, ROOT / "exports")
hm = lambda r: (r["start_local"][11:16], r["end_local"][11:16])
print(f"snapshot {sid} created={created} status={snap['snapshot_status']} ecw_work={snap['ecw_work_status']} pto={snap['pto_status']} mapping={snap['mapping_status']}")
print("provider:", pname, "| facility:", a.facility, fname, "| ecw provider id:", snap["ecw_provider_id"], "| date", a.date)
print("eCW work rows:", [(x.facility_id, x.start, x.end) for x in wh])
print("events:", len(occ), "booked", sum(o.kind == "booked" for o in occ), "blocked", sum(o.kind == "blocked" for o in occ), "facilities", sorted({o.facility_id for o in occ}))
print("reasons:", snap["mismatch_reasons"])
for k, v in st.approaches(sid).items(): print(k, {x: v[x] for x in ("status", "working_min", "occupied_in_work_min", "free_min", "candidate_starts", "max_nonoverlapping")})
print("slot status counts:", {s: sum(1 for r in st.slots(sid) if r["availability_status"] == s) for s in {r["availability_status"] for r in st.slots(sid)}})
for r in st.intervals(sid): 
    if r["kind"].startswith("free_A"): print("  free_A", r["facility_id"], hm(r))
if prev: import json; d = st.diff(prev["snapshot_id"], sid); print("DIFF vs", prev["snapshot_id"], {k: (v if k in ("status", "unknown") else "..") for k, v in d.items()}); print(json.dumps({k: {kk: (len(vv) if isinstance(vv, list) else vv) for kk, vv in v.items()} for k, v in d.items() if k.startswith(("eCW", "PTO"))}))
print("files:", [str(f.relative_to(ROOT)) for f in files]); print("timings:", T)
