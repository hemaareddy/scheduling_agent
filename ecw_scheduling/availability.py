"""Availability engine (independent of Playwright and the APIs).

available = working(F) - merged(booked + blocked + other restrictions, ALL facilities of the provider)

Rules enforced here:
* All arithmetic is done in UTC instants (Python subtracts same-tzinfo aware datetimes by wall
  clock, which is wrong across DST). Local wall times are converted with `localize`, which
  REFUSES nonexistent/ambiguous local times (-> unknown, never guessed).
* Missing / inconsistent inputs make the day UNKNOWN, never available.
* Overlapping working intervals of DIFFERENT facilities are a conflict: that overlap is not offered.
* Durations / start increments / blocked policy are parameters; nothing is hardcoded.
* Synthetic input can never authorise a booking (`authorizes_booking` is False).
NOTE: an unoccupied interval is NOT proven bookable; eCW restrictions are still being investigated.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone, date as Date, time as Time
from typing import Iterable, Optional, Sequence
from zoneinfo import ZoneInfo

UTC = timezone.utc


class Unknown(ValueError):
    """Input missing or inconsistent -> treat as unknown, not available."""


@dataclass(frozen=True, order=True)
class Interval:
    start: datetime        # aware, stored in UTC
    end: datetime

    def __post_init__(self):
        for v in (self.start, self.end):
            if v.tzinfo is None or v.utcoffset() is None:
                raise Unknown("naive datetime")
        object.__setattr__(self, "start", self.start.astimezone(UTC))
        object.__setattr__(self, "end", self.end.astimezone(UTC))
        if not self.start < self.end:
            raise Unknown(f"empty or inverted interval {self.start}..{self.end}")

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60


def localize(day: Date, hhmm: str, tz: ZoneInfo) -> datetime:
    """Local wall time -> aware datetime. Raises Unknown for DST-gap or ambiguous times."""
    try:
        h, m = map(int, hhmm.split(":"))
        naive = datetime.combine(day, Time(h, m))
    except Exception as e:
        raise Unknown(f"bad time {hhmm!r}") from e
    a, b = naive.replace(tzinfo=tz, fold=0), naive.replace(tzinfo=tz, fold=1)
    if a.utcoffset() != b.utcoffset():
        raise Unknown(f"ambiguous local time {naive} (DST fall-back)")
    if a.astimezone(UTC).astimezone(tz).replace(tzinfo=None) != naive:
        raise Unknown(f"nonexistent local time {naive} (DST gap)")
    return a


def local_interval(day: Date, start: Optional[str], end: Optional[str], tz: ZoneInfo) -> Interval:
    if not start or not end:
        raise Unknown("missing start or end")
    return Interval(localize(day, start, tz), localize(day, end, tz))


def merge(intervals: Iterable[Interval]) -> list[Interval]:
    """Union: sorts, merges overlapping AND touching intervals, drops duplicates."""
    out: list[Interval] = []
    for iv in sorted(intervals):
        if out and iv.start <= out[-1].end:
            if iv.end > out[-1].end:
                out[-1] = Interval(out[-1].start, iv.end)
        else:
            out.append(iv)
    return out


def subtract(base: Sequence[Interval], remove: Sequence[Interval]) -> list[Interval]:
    """base - remove (both merged first). Partially overlapping removals are clipped."""
    rem = merge(remove)
    res: list[Interval] = []
    for b in merge(base):
        cur = b.start
        for r in rem:
            if r.end <= cur or r.start >= b.end:
                continue
            if r.start > cur:
                res.append(Interval(cur, r.start))
            cur = max(cur, r.end)
            if cur >= b.end:
                break
        if cur < b.end:
            res.append(Interval(cur, b.end))
    return res


def intersect(a: Sequence[Interval], b: Sequence[Interval]) -> list[Interval]:
    out = []
    for x in merge(a):
        for y in merge(b):
            s, e = max(x.start, y.start), min(x.end, y.end)
            if s < e:
                out.append(Interval(s, e))
    return merge(out)


@dataclass
class Occupied:
    interval: Interval
    kind: str                       # booked | blocked | restriction
    facility_id: Optional[str] = None


@dataclass
class Work:
    interval: Interval
    facility_id: str
    free: bool = True


@dataclass
class Result:
    status: str                              # OK | UNKNOWN
    reasons: list[str] = field(default_factory=list)
    available: dict[str, list[Interval]] = field(default_factory=dict)   # facility_id -> intervals
    conflicts: list[Interval] = field(default_factory=list)              # cross-facility overlaps (withheld)
    working_minutes: float = 0.0
    occupied_minutes_in_work: float = 0.0
    synthetic: bool = False

    @property
    def authorizes_booking(self) -> bool:
        return self.status == "OK" and not self.synthetic     # synthetic data NEVER authorises


def compute_available(work: Sequence[Work], occupied: Sequence[Occupied], *, now: datetime,
                      lead_minutes: int = 0, blocked_policy: str = "occupy",
                      synthetic: bool = False) -> Result:
    """blocked_policy: 'occupy' (safe default: a block removes time) or 'ignore' (only once the
    meaning of a block type is confirmed). Anything else raises."""
    if blocked_policy not in ("occupy", "ignore"):
        raise ValueError("blocked_policy must be 'occupy' or 'ignore'")
    if now.tzinfo is None:
        raise Unknown("now must be aware")
    res = Result(status="OK", synthetic=synthetic)
    wk = [w for w in work if w.free]
    if not wk:
        return Result("UNKNOWN", ["no working intervals provided (unknown, not a day off)"], synthetic=synthetic)
    # cross-facility overlap of working intervals = conflict; withheld from every facility
    by_fac: dict[str, list[Interval]] = {}
    for w in wk:
        by_fac.setdefault(w.facility_id, []).append(w.interval)
    facs = sorted(by_fac)
    for i, f in enumerate(facs):
        for g in facs[i + 1:]:
            res.conflicts += intersect(by_fac[f], by_fac[g])
    res.conflicts = merge(res.conflicts)
    if res.conflicts:
        res.reasons.append("working intervals overlap across facilities; overlap withheld")
    occ = [o.interval for o in occupied if not (o.kind == "blocked" and blocked_policy == "ignore")]
    cutoff = Interval(now - timedelta(days=3650), now + timedelta(minutes=lead_minutes))   # past time is never offered
    restrict = merge(occ + res.conflicts + [cutoff])        # provider-level: ALL facilities
    res.working_minutes = sum(x.minutes for x in merge([w.interval for w in wk]))
    res.occupied_minutes_in_work = sum(x.minutes for x in intersect(merge([w.interval for w in wk]), merge(occ)))
    for f in facs:
        res.available[f] = subtract(by_fac[f], restrict)
    return res


def candidate_slots(free: Sequence[Interval], *, duration_min: int, step_min: int, tz: ZoneInfo) -> list[Interval]:
    """Slots of `duration_min` whose start is on a `step_min` boundary of LOCAL clock time
    (minutes since local midnight) and that fit entirely inside one free interval."""
    if duration_min <= 0 or step_min <= 0:
        raise ValueError("duration_min and step_min must be positive")
    out = []
    dur = timedelta(minutes=duration_min)
    for iv in merge(free):
        cand = iv.start
        while True:
            cand = _next_grid(cand, step_min, tz)
            if cand is None or cand + dur > iv.end:
                break
            out.append(Interval(cand, cand + dur))
            cand = cand + timedelta(seconds=1)
    return out


def _next_grid(after: datetime, step_min: int, tz: ZoneInfo) -> Optional[datetime]:
    """First instant >= `after` whose LOCAL wall clock is a multiple of step_min minutes."""
    t = after.astimezone(UTC).replace(second=0, microsecond=0)
    if t < after.astimezone(UTC):
        t += timedelta(minutes=1)
    for _ in range(0, 24 * 60 + 1):
        loc = t.astimezone(tz)
        if (loc.hour * 60 + loc.minute) % step_min == 0:
            return t
        t += timedelta(minutes=1)
    return None


def synthetic_work(day: Date, tz: ZoneInfo, facility_id: str, spans: Sequence[tuple[str, str]]) -> list[Work]:
    """SYNTHETIC working hours for development/tests only. Never use to authorise a booking."""
    return [Work(local_interval(day, s, e, tz), facility_id) for s, e in spans]
