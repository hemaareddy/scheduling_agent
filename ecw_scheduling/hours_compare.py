"""Working-hours source comparison (eCW vs MyPracticePTO) + three availability approaches.
Pure functions over availability.py primitives; the engine is reused unchanged. Nothing here authorises a booking:
every output is evidence (candidate starts are NOT appointment counts and NOT confirmed bookable).
Facility ids on BOTH sides must first be translated to one key space using an APPROVED mapping; an unmapped PTO location
is kept as "pto:<id>" so it can never silently match an eCW facility."""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import date as Date, datetime
from typing import Optional, Sequence
from zoneinfo import ZoneInfo
from .availability import (Interval, Work, Occupied, merge, subtract, intersect, local_interval,
                           compute_available, candidate_slots)

PTO_USABLE = {"SCHEDULED"}            # INACTIVE_PROVIDER / NOT_SCHEDULED_OR_UNKNOWN rows are never treated as working


def pto_rows_to_work(rows: Sequence[dict], *, provider_id: int, day: Date, location_map: dict[int, str]
                     ) -> tuple[list[Work], list[str]]:
    """PTO availability rows -> Work (facility keys translated via approved location_map). Returns (work, review_notes)."""
    work, notes = [], []
    for r in rows:
        if r.get("provider_id") != provider_id or r.get("date") != day.isoformat():
            continue
        st = r.get("schedule_status")
        if st not in PTO_USABLE:
            notes.append(f"PTO status {st} at location {r.get('location_id')}: not treated as working")
            continue
        loc = r.get("location_id")
        fac = location_map.get(loc, f"pto:{loc}")
        if loc not in location_map:
            notes.append(f"PTO location {loc} has no approved eCW mapping (kept as {fac})")
        tz = ZoneInfo(r["location_timezone"])
        for s in r.get("shifts", []):
            work.append(Work(local_interval(day, s["start_time"], s["end_time"], tz), fac))
        if r.get("pto") or r.get("other_leave_requests"):
            notes.append("PTO/leave entries present: effective hours NOT verified to exclude them; REVIEW_REQUIRED")
        if r.get("data_flags"):
            notes.append(f"PTO data_flags: {r['data_flags']}")
    return work, notes


def _by_fac(work: Sequence[Work]) -> dict[str, list[Interval]]:
    d: dict[str, list[Interval]] = {}
    for w in work:
        if w.free:
            d.setdefault(w.facility_id, []).append(w.interval)
    return {k: merge(v) for k, v in d.items()}


def _mins(iv: Sequence[Interval]) -> float:
    return sum(x.minutes for x in merge(iv))


def compare_work(ecw: Sequence[Work], pto: Sequence[Work]) -> dict:
    e, p = _by_fac(ecw), _by_fac(pto)
    per, issues = {}, []
    for f in sorted(set(e) | set(p)):
        ef, pf = e.get(f, []), p.get(f, [])
        per[f] = {"ecw_min": _mins(ef), "pto_min": _mins(pf), "matching": intersect(ef, pf),
                  "ecw_only": subtract(ef, pf), "pto_only": subtract(pf, ef)}
    all_e, all_p = merge([i for v in e.values() for i in v]), merge([i for v in p.values() for i in v])
    same_time = intersect(all_e, all_p)
    matched_same_fac = merge([i for v in per.values() for i in v["matching"]])
    fac_mismatch = subtract(same_time, matched_same_fac)
    if fac_mismatch:
        issues.append("same time worked in both sources but at DIFFERENT facilities")
    if not p: issues.append("PTO gives no working intervals (unknown, not a day off)")
    if not e: issues.append("eCW gives no working intervals (unknown, not a day off)")
    if set(e) != set(p): issues.append(f"facility sets differ: eCW {sorted(e)} vs PTO {sorted(p)}")
    return {"per_facility": per, "ecw_total_min": _mins(all_e), "pto_total_min": _mins(all_p),
            "matching_min": sum(_mins(v["matching"]) for v in per.values()),
            "facility_mismatch": fac_mismatch, "issues": issues,
            "verdict": "MATCH" if not issues and all(not v["ecw_only"] and not v["pto_only"] for v in per.values()) else "REVIEW_REQUIRED"}


def intersect_work(ecw: Sequence[Work], pto: Sequence[Work]) -> list[Work]:
    """Approach C working set: same provider+facility key only."""
    e, p = _by_fac(ecw), _by_fac(pto)
    return [Work(i, f) for f in sorted(set(e) & set(p)) for i in intersect(e[f], p[f])]


@dataclass
class Approach:
    name: str
    status: str
    working_min: float
    occupied_in_work_min: float
    remaining_min: float
    free: dict[str, list[Interval]]
    starts: dict[str, list[Interval]]
    conflicts: list[Interval] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    def start_set(self) -> set[datetime]:
        """Distinct candidate start instants (any facility). NOT a count of bookable appointments."""
        return {s.start for v in self.starts.values() for s in v}


def run_approach(name: str, work: Sequence[Work], occupied: Sequence[Occupied], *, now: datetime, tz: ZoneInfo,
                 duration_min: int, step_min: int, lead_minutes: int = 0) -> Approach:
    res = compute_available(work, occupied, now=now, lead_minutes=lead_minutes, synthetic=True)
    starts = {f: candidate_slots(v, duration_min=duration_min, step_min=step_min, tz=tz) for f, v in res.available.items()}
    return Approach(name, res.status, res.working_minutes, res.occupied_minutes_in_work,
                    sum(_mins(v) for v in res.available.values()), res.available, starts, res.conflicts, list(res.reasons))


def compare_approaches(ecw: Sequence[Work], pto: Sequence[Work], occupied: Sequence[Occupied], *, now: datetime,
                       tz: ZoneInfo, duration_min: int = 20, step_min: int = 5, lead_minutes: int = 0) -> dict:
    kw = dict(now=now, tz=tz, duration_min=duration_min, step_min=step_min, lead_minutes=lead_minutes)
    A = run_approach("A eCW-hours", ecw, occupied, **kw)
    B = run_approach("B PTO-hours", pto, occupied, **kw) if pto else None
    C = run_approach("C intersection", intersect_work(ecw, pto), occupied, **kw) if pto and intersect_work(ecw, pto) else None
    a, b, c = A.start_set(), (B.start_set() if B else set()), (C.start_set() if C else set())
    return {"A": A, "B": B, "C": C, "A_and_B": a & b, "A_only": a - b, "B_only": b - a, "A_and_C": a & c}
