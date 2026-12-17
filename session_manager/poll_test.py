"""Non-overlapping polling test: checks session validity on a fixed schedule using the
SAME long-lived browser. Each poll is a read-only ``ensure_authenticated()``; there is
no login, no navigation, no keep-alive traffic and no recovery attempt."""

from __future__ import annotations

import asyncio
import statistics
import time

from .detection import TERMINAL, AuthStatus
from .manager import SessionManager
from .recorder import Recorder


def build_schedule(interval_s: float, duration_s: float, checkpoints_s: tuple[float, ...]) -> list[float]:
    """Offsets (seconds from t0): 0, interval, 2*interval, ... plus every checkpoint
    that is not already a multiple of the interval."""
    pts = {0.0}
    k = 1
    while k * interval_s <= duration_s + 1e-9:
        pts.add(round(k * interval_s, 6))
        k += 1
    pts.update(round(c, 6) for c in checkpoints_s if c <= duration_s + 1e-9)
    return sorted(pts)


async def run_poll_test(mgr: SessionManager, rec: Recorder, *, interval_s: float = 300.0,
                        duration_s: float = 3600.0,
                        checkpoints_s: tuple[float, ...] = (300, 900, 1800, 3600),
                        stop_on_terminal: bool = True, clock=time.monotonic) -> dict:
    schedule = build_schedule(interval_s, duration_s, checkpoints_s)
    cps = {round(c, 6) for c in checkpoints_s}
    t0 = clock()
    rec.emit("poll_test_started", interval_s=interval_s, duration_s=duration_s,
             checkpoints_s=sorted(cps), scheduled_polls=len(schedule))
    polls: list[dict] = []
    skipped = 0
    stopped_reason = "duration_reached"
    i = 0
    while i < len(schedule):
        due = schedule[i]
        wait = t0 + due - clock()
        if wait > 0:
            await asyncio.sleep(wait)
        # Never run two checks back to back to "catch up": drop ticks we are already late for
        # (a later tick that is still in the future will be the next poll).
        now_off = clock() - t0
        j = i
        while j + 1 < len(schedule) and schedule[j + 1] <= now_off and schedule[j] not in cps:
            j += 1
        if j != i:
            skipped += j - i
            rec.emit("ticks_skipped", count=j - i, late_by_s=round(now_off - due, 3))
            i = j
            due = schedule[i]
        chk = await mgr.ensure_authenticated()
        actual = clock() - t0
        rowrec = {"n": len(polls), "scheduled_offset_s": due, "actual_offset_s": round(actual, 3),
                  "drift_s": round(actual - due, 3), "checkpoint": due in cps,
                  "status": chk.status.value, "reason": chk.reason, "auth_check_ms": round(chk.duration_ms, 1),
                  "path": chk.path, "indicator_hits": chk.indicator_hits, "frames": chk.frames,
                  "text_inspected": chk.text_inspected}
        polls.append(rowrec)
        rec.emit("poll", **rowrec)
        if stop_on_terminal and chk.status in TERMINAL:
            stopped_reason = f"terminal:{chk.status.value}"
            rec.emit("session_not_usable", status=chk.status.value, reason=chk.reason, offset_s=round(actual, 1),
                     note="no re-login or recovery is attempted in Phase 1")
            break
        i += 1
    summary = summarize(polls, skipped, stopped_reason, interval_s, duration_s, sorted(cps))
    summary["manager"] = mgr.measurements()
    rec.emit("poll_test_finished", stopped_reason=stopped_reason)
    rec.write_summary(summary)
    return summary


def summarize(polls: list[dict], skipped: int, stopped_reason: str, interval_s: float,
              duration_s: float, checkpoints_s: list[float]) -> dict:
    durs = [p["auth_check_ms"] for p in polls]
    ok_offsets = [p["actual_offset_s"] for p in polls if p["status"] == AuthStatus.AUTHENTICATED.value]
    bad = [p for p in polls if p["status"] != AuthStatus.AUTHENTICATED.value]
    first_bad = bad[0] if bad else None
    last_ok_before_bad = None
    if first_bad:
        prior = [p["actual_offset_s"] for p in polls if p["n"] < first_bad["n"]
                 and p["status"] == AuthStatus.AUTHENTICATED.value]
        last_ok_before_bad = prior[-1] if prior else None
    cp = {}
    for c in checkpoints_s:
        hit = next((p for p in polls if p["scheduled_offset_s"] == c), None)
        cp[f"{c / 60:g}min"] = hit["status"] if hit else "NOT_REACHED"
    status_counts: dict[str, int] = {}
    for p in polls:
        status_counts[p["status"]] = status_counts.get(p["status"], 0) + 1
    return {
        "interval_s": interval_s, "duration_s": duration_s, "polls": len(polls), "skipped_ticks": skipped,
        "stopped_reason": stopped_reason, "status_counts": status_counts, "checkpoints": cp,
        "auth_check_ms": ({"min": min(durs), "median": round(statistics.median(durs), 1), "max": max(durs)}
                          if durs else None),
        "max_drift_s": max((abs(p["drift_s"]) for p in polls), default=None),
        "last_authenticated_offset_s": ok_offsets[-1] if ok_offsets else None,
        "first_non_authenticated": ({"offset_s": first_bad["actual_offset_s"], "status": first_bad["status"],
                                     "last_ok_before_s": last_ok_before_bad,
                                     "note": "expiry is only bracketed by poll spacing"} if first_bad else None),
    }
