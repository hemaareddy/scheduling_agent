"""Unit tests - SYNTHETIC data only. Nothing here reflects a real provider or authorises a booking."""
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo
import pytest
from ecw_scheduling.availability import (Interval, Unknown, Occupied, Work, localize, local_interval, merge,
    subtract, intersect, compute_available, candidate_slots, synthetic_work)

TZ = ZoneInfo("America/Chicago")
D = date(2026, 12, 14)
NOW = datetime(2026, 12, 14, 6, 0, tzinfo=TZ)            # before the working day
iv = lambda a, b, d=D: local_interval(d, a, b, TZ)
occ = lambda a, b, k="booked", f="A": Occupied(iv(a, b), k, f)
wk = lambda spans, f="A": synthetic_work(D, TZ, f, spans)
mins = lambda L: [(x.start.astimezone(TZ).strftime("%H:%M"), x.end.astimezone(TZ).strftime("%H:%M")) for x in L]


def run(work, occupied, now=NOW, **kw):
    return compute_available(work, occupied, now=now, synthetic=True, **kw)


def test_basic_subtraction_and_lunch_gap():
    r = run(wk([("08:00", "12:00"), ("13:00", "17:00")]), [occ("10:00", "10:20")])
    assert mins(r.available["A"]) == [("08:00", "10:00"), ("10:20", "12:00"), ("13:00", "17:00")]
    assert r.working_minutes == 480 and r.occupied_minutes_in_work == 20


def test_overlapping_and_duplicate_booked_are_merged():
    r = run(wk([("08:00", "12:00")]), [occ("09:00", "09:30"), occ("09:00", "09:30"), occ("09:15", "10:00")])
    assert mins(r.available["A"]) == [("08:00", "09:00"), ("10:00", "12:00")]
    assert r.occupied_minutes_in_work == 60            # merged, not 30+30+45


def test_touching_intervals_merge():
    assert len(merge([iv("09:00", "09:30"), iv("09:30", "10:00")])) == 1


def test_appointment_partially_outside_working_hours_is_clipped():
    r = run(wk([("08:00", "12:00")]), [occ("07:30", "08:20"), occ("11:45", "12:30")])
    assert mins(r.available["A"]) == [("08:20", "11:45")]
    assert r.occupied_minutes_in_work == 20 + 15


def test_occupied_entirely_outside_working_hours_changes_nothing():
    r = run(wk([("08:00", "12:00")]), [occ("13:00", "14:00")])
    assert mins(r.available["A"]) == [("08:00", "12:00")]


def test_blocked_whole_day_leaves_nothing_by_default():
    r = run(wk([("08:00", "17:00")]), [occ("08:00", "17:00", "blocked", "0")])
    assert r.available["A"] == []


def test_blocked_policy_ignore_is_explicit_and_opt_in():
    r = run(wk([("08:00", "17:00")]), [occ("08:00", "17:00", "blocked", "0")], blocked_policy="ignore")
    assert mins(r.available["A"]) == [("08:00", "17:00")]
    with pytest.raises(ValueError):
        run(wk([("08:00", "17:00")]), [], blocked_policy="maybe")


def test_provider_conflict_across_facilities_blocks_other_facility():
    work = wk([("08:00", "12:00")], "A") + wk([("13:00", "17:00")], "B")
    r = run(work, [occ("09:00", "10:00", f="B")])        # booked at B while the provider is at A
    assert mins(r.available["A"]) == [("08:00", "09:00"), ("10:00", "12:00")]


def test_overlapping_working_intervals_across_facilities_are_withheld():
    work = wk([("08:00", "12:00")], "A") + wk([("11:00", "15:00")], "B")
    r = run(work, [])
    assert mins(r.conflicts) == [("11:00", "12:00")]
    assert mins(r.available["A"]) == [("08:00", "11:00")] and mins(r.available["B"]) == [("12:00", "15:00")]


def test_past_time_is_excluded_and_lead_time_respected():
    now = datetime(2026, 12, 14, 9, 10, tzinfo=TZ)
    r = run(wk([("08:00", "12:00")]), [], now=now)
    assert mins(r.available["A"]) == [("09:10", "12:00")]
    r = run(wk([("08:00", "12:00")]), [], now=now, lead_minutes=50)
    assert mins(r.available["A"]) == [("10:00", "12:00")]


def test_whole_day_in_past_is_empty():
    r = run(wk([("08:00", "12:00")]), [], now=datetime(2026, 12, 15, tzinfo=TZ))
    assert r.available["A"] == []


def test_missing_working_hours_is_unknown_not_available():
    r = run([], [occ("09:00", "10:00")])
    assert r.status == "UNKNOWN" and r.available == {} and not r.authorizes_booking


def test_free_false_work_interval_is_not_working():
    r = run([Work(iv("08:00", "12:00"), "A", free=False)], [])
    assert r.status == "UNKNOWN"


@pytest.mark.parametrize("s,e", [(None, "10:00"), ("10:00", None), ("", ""), ("10:30", "10:00"), ("10:00", "10:00"), ("25:00", "26:00"), ("ab", "cd")])
def test_inconsistent_interval_raises_unknown(s, e):
    with pytest.raises(Unknown):
        iv(s, e)


def test_naive_datetime_rejected():
    with pytest.raises(Unknown):
        Interval(datetime(2026, 12, 14, 8), datetime(2026, 12, 14, 9))


def test_synthetic_never_authorizes_booking():
    r = run(wk([("08:00", "12:00")]), [])
    assert r.status == "OK" and r.synthetic and not r.authorizes_booking
    real = compute_available(wk([("08:00", "12:00")]), [], now=NOW, synthetic=False)
    assert real.authorizes_booking


def test_candidate_slots_durations_and_step_are_parameters():
    free = [iv("08:00", "09:00")]
    assert mins(candidate_slots(free, duration_min=30, step_min=15, tz=TZ)) == [("08:00", "08:30"), ("08:15", "08:45"), ("08:30", "09:00")]
    assert mins(candidate_slots(free, duration_min=20, step_min=20, tz=TZ)) == [("08:00", "08:20"), ("08:20", "08:40"), ("08:40", "09:00")]
    assert candidate_slots(free, duration_min=61, step_min=15, tz=TZ) == []
    with pytest.raises(ValueError):
        candidate_slots(free, duration_min=0, step_min=15, tz=TZ)


def test_slots_never_overlap_occupied_or_blocked():
    work = wk([("08:00", "12:00")])
    occupied = [occ("09:10", "09:40"), occ("10:00", "10:15", "blocked")]
    r = run(work, occupied)
    slots = candidate_slots(r.available["A"], duration_min=30, step_min=5, tz=TZ)
    assert slots
    for s in slots:
        for o in occupied:
            assert s.end <= o.interval.start or s.start >= o.interval.end


def test_slot_start_snaps_to_step_grid():
    free = [iv("08:07", "09:00")]
    assert mins(candidate_slots(free, duration_min=15, step_min=15, tz=TZ))[0] == ("08:15", "08:30")


def test_dst_spring_forward_minutes_are_real_elapsed_time():
    d = date(2027, 3, 14)                      # 02:00 -> 03:00 gap
    a = local_interval(d, "01:00", "04:00", TZ)
    assert a.minutes == 120                    # NOT 180 (wall-clock subtraction would say 180)


def test_dst_fall_back_minutes_are_real_elapsed_time():
    d = date(2026, 11, 1)                      # 02:00 -> 01:00 repeat
    a = local_interval(d, "00:00", "03:00", TZ)
    assert a.minutes == 240                    # 4 real hours


def test_nonexistent_and_ambiguous_local_times_are_unknown():
    with pytest.raises(Unknown):
        localize(date(2027, 3, 14), "02:30", TZ)
    with pytest.raises(Unknown):
        localize(date(2026, 11, 1), "01:30", TZ)


def test_dst_day_slot_generation_stays_on_wall_clock_grid():
    d = date(2027, 3, 14)
    free = [local_interval(d, "03:00", "05:00", TZ)]
    sl = mins(candidate_slots(free, duration_min=60, step_min=30, tz=TZ))
    assert sl == [("03:00", "04:00"), ("03:30", "04:30"), ("04:00", "05:00")]


def test_subtract_and_intersect_primitives():
    assert subtract([iv("08:00", "12:00")], []) == [iv("08:00", "12:00")]
    assert subtract([iv("08:00", "12:00")], [iv("07:00", "13:00")]) == []
    assert mins(intersect([iv("08:00", "10:00")], [iv("09:00", "11:00")])) == [("09:00", "10:00")]
