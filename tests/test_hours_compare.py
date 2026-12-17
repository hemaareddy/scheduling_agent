from datetime import date, datetime
from zoneinfo import ZoneInfo
from ecw_scheduling.availability import Work, Occupied, local_interval
from ecw_scheduling.hours_compare import compare_work, compare_approaches, pto_rows_to_work, intersect_work
TZ = ZoneInfo("America/Chicago"); D = date(2026, 12, 16); NOW = datetime(2026, 12, 15, 8, tzinfo=TZ)
W = lambda f, s, e: Work(local_interval(D, s, e, TZ), f)
O = lambda s, e, f="11": Occupied(local_interval(D, s, e, TZ), "booked", f)

def test_identical_hours_match():
    r = compare_work([W("11", "09:00", "12:00")], [W("11", "09:00", "12:00")])
    assert r["verdict"] == "MATCH" and r["matching_min"] == 180

def test_lunch_gap_is_ecw_only_and_pto_only_split():
    r = compare_work([W("11", "09:00", "12:00"), W("11", "13:00", "17:00")], [W("11", "08:00", "17:00")])
    f = r["per_facility"]["11"]
    assert r["verdict"] == "REVIEW_REQUIRED" and r["matching_min"] == 420
    assert sum(x.minutes for x in f["pto_only"]) == 120 and not f["ecw_only"]

def test_facility_mismatch_flagged_not_matched():
    r = compare_work([W("4", "09:00", "12:00")], [W("14", "09:00", "12:00")])
    assert r["matching_min"] == 0 and r["facility_mismatch"] and r["verdict"] == "REVIEW_REQUIRED"

def test_missing_pto_is_unknown_not_dayoff():
    r = compare_work([W("11", "09:00", "12:00")], [])
    assert any("unknown" in i for i in r["issues"])

def test_pto_status_not_scheduled_never_working():
    rows = [{"provider_id": 8, "date": "2026-12-16", "schedule_status": "NOT_SCHEDULED_OR_UNKNOWN", "location_id": None, "shifts": []},
            {"provider_id": 9, "date": "2026-12-16", "schedule_status": "INACTIVE_PROVIDER", "location_id": 4, "location_timezone": "America/Chicago",
             "shifts": [{"start_time": "08:00", "end_time": "17:00"}]}]
    for pid in (8, 9):
        w, notes = pto_rows_to_work(rows, provider_id=pid, day=D, location_map={4: "11"}); assert w == [] and notes

def test_unmapped_location_cannot_match_ecw_facility():
    rows = [{"provider_id": 1, "date": "2026-12-16", "schedule_status": "SCHEDULED", "location_id": 9, "location_timezone": "America/Chicago",
             "shifts": [{"start_time": "09:00", "end_time": "12:00"}]}]
    w, notes = pto_rows_to_work(rows, provider_id=1, day=D, location_map={})
    assert w[0].facility_id == "pto:9" and intersect_work([W("9", "09:00", "12:00")], w) == []

def test_pto_entries_force_review_note():
    rows = [{"provider_id": 1, "date": "2026-12-16", "schedule_status": "SCHEDULED", "location_id": 4, "location_timezone": "America/Chicago",
             "shifts": [{"start_time": "09:00", "end_time": "12:00"}], "pto": [{"x": 1}]}]
    _, notes = pto_rows_to_work(rows, provider_id=1, day=D, location_map={4: "11"}); assert any("REVIEW_REQUIRED" in n for n in notes)

def test_approaches_same_occupied_other_facility_blocks_all():
    occ = [O("10:00", "10:30", f="14")]            # booking at another facility still removes time everywhere
    r = compare_approaches([W("11", "09:00", "12:00")], [W("11", "08:00", "17:00")], occ, now=NOW, tz=TZ)
    ten = local_interval(D, "10:00", "10:20", TZ).start
    assert ten not in r["A"].start_set() and ten not in r["B"].start_set() and ten not in r["C"].start_set()
    assert r["C"].working_min == 180 and r["B"].working_min == 540
    assert r["B_only"] and not r["A_only"]          # PTO's wider hours only add starts

def test_overlapping_starts_not_appointment_count():
    r = compare_approaches([W("11", "09:00", "09:30")], [W("11", "09:00", "09:30")], [], now=NOW, tz=TZ)
    assert len(r["A"].start_set()) == 3 and r["A"].remaining_min == 30   # 09:00,09:05,09:10 overlap; only 1 real 20-min booking fits... plus remainder

def test_past_cutoff_applies_equally():
    late = datetime(2026, 12, 16, 11, 0, tzinfo=TZ)
    r = compare_approaches([W("11", "09:00", "12:00")], [W("11", "09:00", "12:00")], [], now=late, tz=TZ)
    assert r["A"].start_set() == r["B"].start_set() and min(r["A"].start_set()) >= late
