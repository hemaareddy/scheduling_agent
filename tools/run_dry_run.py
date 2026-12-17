"""END-TO-END DRY RUN (no OK, no Save). Uses test_data/test_appointment.json and the verified functions.
Fills + validates the form, then CANCELS it (discarding: 'No' on the verified save-changes prompt) and re-checks the slot is still empty.
Pauses (exits non-zero, form left open) on any unexpected popup, mismatch or checkbox change."""
APPROVED = {"MU-OBJ-304C"}      # informational MU reminder: approved for ATTENDED TEST RUNS only (user, 2026-12-15); unattended runs must pass set()
import sys, pathlib, time, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from datetime import datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright
from ecw_scheduling import workflow as w, appointment_form as af, session as sess
from ecw_scheduling.safety import writes_enabled
from ecw_scheduling.test_request import load
from ecw_scheduling.schedule_reader import read_events, read_work_hours
from ecw_scheduling.availability import Work, Occupied, local_interval, compute_available, candidate_slots

R = load("test_data/test_appointment.json"); TZ = ZoneInfo("America/Chicago"); T = {}; LOG = []
assert not writes_enabled(), "ALLOW_APPOINTMENT_WRITES must be off"
raw = json.load(open("test_data/test_appointment.json", encoding="utf-8"))["appointment"]
END = raw["end_time"]; VT = raw["visit_type"].split()[0]       # 'Sick'
def step(name, f):
    t = time.perf_counter(); r = f(); T[name] = round(time.perf_counter() - t, 2); LOG.append(f"OK  {name} ({T[name]}s)"); return r
def stop(msg):
    print("\n".join(LOG)); print("PAUSED:", msg); sys.exit(3)
def ampm(hhmm): h, m = map(int, hhmm.split(":")); return f"{(h % 12) or 12:02d}:{m:02d} {'am' if h < 12 else 'pm'}"

with sync_playwright() as p:
    _b = p.chromium.connect_over_cdp("http://127.0.0.1:9222"); pg = _b.contexts[0].pages[-1]
    try:  # the schedule UI loads several seconds after login; wait for it explicitly
        pg.locator("#myprovider-lookupIpt1:visible").wait_for(state="visible", timeout=90000)
    except Exception:
        stop("schedule page did not finish loading within 90 s (provider field not visible); nothing was changed")
    try:
        LOG.append("form cleanup: " + af.discard_open_form(pg))
    except af.ManualReviewRequired as e: stop(str(e))
    # 1-3 schedule, ALL facilities, engine
    step("select_provider_if_needed", lambda: None if w.current_provider_text(pg) == raw["provider_name"] else w.select_provider(pg, raw["provider_name"]))
    step("select_all_facilities", lambda: w.select_facilities(pg, None))
    step("select_date", lambda: w.select_date(pg, R.date.isoformat()))
    step("refresh", lambda: w.refresh_schedule(pg))
    ev = step("extract_events", lambda: read_events(pg)); wh = [x for x in read_work_hours(pg) if x.provider_id == R.provider_id]
    work = [Work(local_interval(R.date, x.start, x.end, TZ), x.facility_id, x.free) for x in wh]
    occ = [Occupied(local_interval(R.date, e.start, e.end, TZ), e.event_type, e.facility_id) for e in ev if e.date == R.date.isoformat() and e.start and e.end]
    res = compute_available(work, occ, now=datetime.now(TZ), synthetic=True)
    hh, mm = map(int, R.start_time.split(":")); need = int((int(END[:2])*60+int(END[3:])) - (hh*60+mm))
    starts = [s.start.astimezone(TZ).strftime("%H:%M") for s in candidate_slots(res.available.get(R.facility_id, []), duration_min=need, step_min=5, tz=TZ)]
    LOG.append(f"engine: events={len(occ)} (facilities {sorted({o.facility_id for o in occ})}), {need}-min candidate at {R.start_time}: {R.start_time in starts}")
    if R.start_time not in starts: stop("requested slot is no longer a candidate")
    # store the calculated availability (events were extracted with ALL facilities selected) - non-fatal if it fails
    try:
        from ecw_scheduling.snapshot_service import take_snapshot
        sid, created, files, sm = step("store_snapshot", lambda: take_snapshot(events=ev, work_rows=read_work_hours(pg), provider_name=raw["provider_name"],
            ecw_provider_id=R.provider_id, facility_id=R.facility_id, facility_name=raw["facility_name"], day=R.date, tz=TZ, timings=dict(T), duration_min=need))
        LOG.append(f"availability snapshot {sid} created={created} status={sm['status']} pto={sm['pto_status']} mapping={sm['mapping']} | "
                   + " ".join(f"{k}:{(sm[k] or {}).get('status')}/{(sm[k] or {}).get('candidate_starts')} starts/{(sm[k] or {}).get('free_min')} free min" for k in 'ABC')
                   + f" | db=data/availability.db csv={[f.name for f in files]}")
    except Exception as e: LOG.append(f"WARNING: availability snapshot NOT stored ({type(e).__name__}: {e})")
    step("select_facility", lambda: w.select_facilities(pg, [int(R.facility_id)])); step("refresh_facility", lambda: w.refresh_schedule(pg))
    # 4 open form
    step("open_form", lambda: af.open_form_at(pg, R.start_time)); base = af.checkbox_state(pg); LOG.append(f"checkboxes at open: {base}")
    af.start_checkbox_watch(pg); af.watch_step(pg, "after_open")
    d = af.read_defaults(pg); LOG.append(f"defaults: {d['start_time']}-{d['end_time']} {d['provider']} / {d['facility']} / {d['visit_status']}")
    try: LOG.append("alerts popup #1: " + af.handle_alerts_popup(pg, 1500, approved=APPROVED))
    except af.ManualReviewRequired as e: stop(str(e))
    # 5 patient
    af.watch_step(pg, "search_dob"); step("search_dob", lambda: af.search_patient_by_dob(pg, R.dob.strftime("%m%d%Y")))
    rows = af.match_rows(pg, R.patient_name, R.account_number, R.dob.strftime("%m/%d/%Y"))
    LOG.append(f"dob rows={len(rows)}, name+acct+dob matches={sum(1 for r in rows if r['name'] and r['acct'] and r['dob'])}")
    af.watch_step(pg, "select_patient")
    try: step("select_patient", lambda: af.select_verified_patient(pg, R.patient_name, R.account_number, R.dob.strftime("%m/%d/%Y")))
    except af.FormError as e: stop(str(e))
    af.watch_step(pg, "alerts_popup_2")
    try: LOG.append("alerts popup #2: " + af.handle_alerts_popup(pg, 8000, approved=APPROVED))
    except af.ManualReviewRequired as e: stop(str(e))
    cb1 = af.checkbox_state(pg); LOG.append(f"checkboxes after patient: changed={ {k:v for k,v in cb1.items() if base.get(k)!=v} }")
    # 6-7 visit type, end time, reason
    af.watch_step(pg, "select_visit_type"); vt = step("select_visit_type", lambda: af.select_visit_type(pg, VT)); LOG.append(f"visit type record: {vt}")
    cb2 = af.checkbox_state(pg); EXP = af.expected_checkboxes(base, vt)
    LOG.append(f"checkboxes after visit type: changed={ {k:v for k,v in cb2.items() if base.get(k)!=v} } | expected from visit-type config (ReqCopay={vt.get('ReqCopay')}, ReqClaim={vt.get('ReqClaim')}): {EXP}")
    LOG.append(f"end time after visit type: {af.read_defaults(pg)['end_time']}")
    af.watch_step(pg, "set_end_time"); step("set_end_time", lambda: af.set_end_time(pg, ampm(END)))
    af.watch_step(pg, "fill_reason"); step("fill_reason", lambda: af.fill_reason(pg, R.visit_reason)); pg.wait_for_timeout(2500)
    cb3 = af.checkbox_state(pg); LOG.append(f"checkboxes final: {cb3} | matches expected: {cb3 == EXP}")
    chg = af.checkbox_changes(pg); LOG.append(f"checkbox change log: {[(c['step'], c['id'], c['to'], c['lastEvent'] and c['lastEvent'].get('id')) for c in chg]}")
    if cb3 != EXP or any(c["id"] != "newAppointmentIpt13" or c["step"] != "select_visit_type" for c in chg):
        stop("unexpected checkbox change(s) - form left open for investigation")
    try: LOG.append("alerts popup #3: " + af.handle_alerts_popup(pg, 1000, approved=APPROVED))
    except af.ManualReviewRequired as e: stop(str(e))
    # 8 validate + screenshot
    d = af.read_defaults(pg); LOG.append(f"final fields: {d}  (POS is informational, not validated: it differs per facility)")
    R2 = R; bad = []
    for k, want in (("date", R.date.strftime("%m/%d/%Y")), ("start_time", ampm(R.start_time)), ("end_time", ampm(END)), ("visit_type", f"{vt['Name']} ({vt['Name']})"),
                    ("visit_status", "PEN (Pending)"), ("reason", R.visit_reason), ("provider", raw["provider_name"]), ("resource", raw["provider_name"])):
        if d[k] != want: bad.append(f"{k}: {d[k]!r} != {want!r}")
    if raw["facility_name"].split(":")[-1].strip() not in d["facility"]: bad.append(f"facility {d['facility']!r}")
    LOG.append("validation mismatches: " + (str(bad) if bad else "none"))
    tok = [t for t in R.patient_name.replace(",", " ").split() if len(t) > 1 and t.lower() != "test"] + [R.dob.strftime("%m/%d/%Y")]
    undo = af.mask_patient_text(pg, tok); pg.screenshot(path="docs/screenshots/step1/06_dry-run-completed-form-masked.png"); undo()
    if bad: stop("field mismatch - form left open")
    if "--stop-before-info" in sys.argv:
        print("\n".join(LOG)); print("timings:", T); print("STOPPED BEFORE INFO (requested): form is open and filled; nothing clicked beyond the verified steps; OK/Save never clicked."); sys.exit(0)
    # CANCEL (discard) and verify nothing was created
    af.watch_step(pg, "cancel"); LOG.append("cancel: " + step("cancel_form", lambda: af.discard_open_form(pg)))
    step("refresh_after_cancel", lambda: w.refresh_schedule(pg))
    ev2 = read_events(pg); LOG.append(f"events in the requested window after cancel: {[e for e in ev2 if e.date == R.date.isoformat() and e.start and e.start < END and e.end and e.end > R.start_time]}")
    try: LOG.append("logout: " + step("logout", lambda: sess.logout(pg)))
    except af.ManualReviewRequired as e: stop(str(e))
    T["total_s"] = round(sum(T.values()), 1)
    sess.close_browser(_b); LOG.append("browser closed")
print("\n".join(LOG)); print("timings:", T); print("Cancelled; OK/Save never clicked. writes_enabled =", writes_enabled())
