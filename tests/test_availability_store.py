import csv
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo
import pytest
from ecw_scheduling.availability import Work, Occupied, local_interval
from ecw_scheduling.availability_store import AvailabilityStore, make_snapshot
TZ = ZoneInfo("America/Chicago"); D = date(2026, 12, 17)
W = lambda f, s, e: Work(local_interval(D, s, e, TZ), f)
O = lambda s, e, f="4", k="booked": Occupied(local_interval(D, s, e, TZ), k, f)
T0 = datetime(2026, 12, 16, 8, 0, tzinfo=TZ)

def snap(ecw=None, occ=(), pto="same", at=T0, allfac=True, pto_status="OK", **kw):
    ecw = ecw if ecw is not None else [W("4", "09:00", "10:00")]
    pw = ecw if pto == "same" else pto
    return make_snapshot(ecw_provider_id="16835", provider_name="DASARI,VIVEKANANDA", facility_id="4", facility_name="Lone Star Pediatrics",
        appt_date=D, tz=TZ, extracted_at=at, ecw_work=ecw, occupied=list(occ), pto_work=pw, pto_status=pto_status if pw is not None else "NO_COUNTERPART",
        mapping_status="APPROVED", all_facilities_extracted=allfac, **kw)

@pytest.fixture
def st(): s = AvailabilityStore(":memory:"); yield s; s.close()

def test_idempotent_and_history_preserved(st):
    a = snap(); i1, c1 = st.save_snapshot(a); i2, c2 = st.save_snapshot(a)
    assert i1 == i2 and c1 and not c2
    assert st.db.execute("select count(*) from schedule_snapshots").fetchone()[0] == 1
    n = st.db.execute("select count(*) from available_slots").fetchone()[0]
    st.save_snapshot(a); assert st.db.execute("select count(*) from available_slots").fetchone()[0] == n
    i3, c3 = st.save_snapshot(snap(at=T0 + timedelta(minutes=5)))      # later extraction -> new snapshot, old kept
    assert c3 and i3 != i1 and st.get(i1)

def test_no_patient_columns(st):
    cols = {r[1].lower() for t in ("schedule_snapshots", "schedule_intervals", "available_slots", "approach_results")
            for r in st.db.execute(f"pragma table_info({t})")}
    assert not cols & {"patient", "patient_name", "dob", "account", "account_number", "reason", "visit_reason", "mrn", "insurance"}

def test_latest_complete_ignores_incomplete(st):
    a, _ = st.save_snapshot(snap(at=T0)); b, _ = st.save_snapshot(snap(at=T0 + timedelta(minutes=5), allfac=False))
    assert st.get(b)["snapshot_status"] == "INCOMPLETE"
    assert st.latest_complete("16835", "4", "2026-12-17")["snapshot_id"] == a
    c, _ = st.save_snapshot(snap(at=T0 + timedelta(minutes=9)))
    assert st.latest_complete("16835", "4", "2026-12-17")["snapshot_id"] == c and st.previous_complete(c)["snapshot_id"] == a

def test_pto_missing_is_unknown_not_unavailable(st):
    s = snap(pto=None)
    i, _ = st.save_snapshot(s)
    ap = st.approaches(i); assert ap["B"]["status"] == "UNKNOWN" and ap["B"]["free_min"] is None and ap["C"]["status"] == "UNKNOWN"
    sl = st.slots(i); assert sl and all(r["in_pto"] is None and r["availability_status"] == "ECW_ONLY_PTO_UNKNOWN" for r in sl)

def test_other_facility_booking_removes_time_in_all_approaches(st):
    i, _ = st.save_snapshot(snap(occ=[O("09:20", "09:40", f="14")]))
    starts = {r["start_local"][11:16] for r in st.slots(i)}
    assert "09:20" not in starts and "09:15" not in starts and "09:00" in starts and "09:40" in starts
    assert any(r["kind"] == "booked" and r["facility_id"] == "14" for r in st.intervals(i))

def test_pto_only_status_for_lunch_gap(st):
    i, _ = st.save_snapshot(snap(ecw=[W("4", "09:00", "10:00"), W("4", "11:00", "12:00")], pto=[W("4", "09:00", "12:00")]))
    sl = st.slots(i); assert {r["availability_status"] for r in sl} == {"COMMON", "PTO_ONLY"}
    assert any(r["start_local"][11:16] == "10:30" and r["in_ecw"] == 0 and r["in_pto"] == 1 for r in sl)

def test_capacity_not_start_count(st):
    i, _ = st.save_snapshot(snap(ecw=[W("4", "09:00", "10:00")]))
    a = st.approaches(i)["A"]; assert a["candidate_starts"] == 9 and a["max_nonoverlapping"] == 3

def test_diff_new_booking_makes_slots_occupied_with_cause(st):
    a, _ = st.save_snapshot(snap(at=T0)); b, _ = st.save_snapshot(snap(occ=[O("09:20", "09:40")], at=T0 + timedelta(minutes=5)))
    d = st.diff(a, b); e = d["eCW (A)"]
    assert e["newly_occupied"] and all(c == "overlapping_occupied_interval_appeared" for _, _, c in e["newly_occupied"])
    assert d["occupied_interval_changes"]["appeared"] and "not asserted" in d["occupied_interval_changes"]["note"]
    assert not e["newly_available"] and e["unchanged"]

def test_diff_removed_booking_newly_available(st):
    a, _ = st.save_snapshot(snap(occ=[O("09:20", "09:40")], at=T0)); b, _ = st.save_snapshot(snap(at=T0 + timedelta(minutes=5)))
    e = st.diff(a, b)["eCW (A)"]
    assert e["newly_available"] and all(c == "overlapping_occupied_interval_removed" for _, _, c in e["newly_available"])

def test_diff_working_hours_and_facility_change(st):
    a, _ = st.save_snapshot(snap(at=T0))
    b, _ = st.save_snapshot(snap(ecw=[W("4", "09:00", "10:30")], at=T0 + timedelta(minutes=5)))
    d = st.diff(a, b)
    assert d["working_hours_changes"]["ecw_work"]["added"] and not d["facility_changes"]["changed"]
    assert all(c == "working_hours_added" for _, _, c in d["eCW (A)"]["newly_available"])

def test_diff_unexplained_not_labelled_booking(st):
    a, _ = st.save_snapshot(snap(at=T0))
    b, _ = st.save_snapshot(snap(at=datetime(2026, 12, 17, 9, 12, tzinfo=TZ)))    # extraction later: earlier slots now past
    d = st.diff(a, b)["eCW (A)"]
    assert d["newly_occupied"] and {c for _, _, c in d["newly_occupied"]} <= {"past_cutoff"}

def test_diff_unknown_when_incomplete_or_params_differ(st):
    a, _ = st.save_snapshot(snap(at=T0)); b, _ = st.save_snapshot(snap(at=T0 + timedelta(minutes=5), allfac=False))
    assert st.diff(a, b)["status"] == "UNKNOWN"
    c, _ = st.save_snapshot(snap(at=T0 + timedelta(minutes=7), duration_min=30))
    assert st.diff(a, c)["status"] == "UNKNOWN"

def test_diff_pto_unknown_when_pto_missing_in_one(st):
    a, _ = st.save_snapshot(snap(at=T0)); b, _ = st.save_snapshot(snap(pto=None, at=T0 + timedelta(minutes=5)))
    d = st.diff(a, b); assert d["PTO (B)"]["status"] == "UNKNOWN" and d["status"] == "REVIEW_REQUIRED"

def test_csv_export(st, tmp_path):
    i, _ = st.save_snapshot(snap(ecw=[W("4", "09:00", "10:00")], pto=[W("4", "09:00", "10:30")]))
    paths = st.export_csv(i, tmp_path); assert len(paths) == 3
    slots = [p for p in paths if p.name.endswith("_slots.csv")][0]
    rows = list(csv.DictReader(open(slots, encoding="utf-8-sig")))
    assert rows and rows[0]["bookable_authorization"].startswith("NO") and {"in_eCW_A", "in_PTO_B", "in_common_C"} <= set(rows[0])
    assert "PTO_ONLY" in {r["status"] for r in rows}
