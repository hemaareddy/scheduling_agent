"""Local SQLite store for calculated availability snapshots (validation / history only).
- NO patient data is accepted or stored: only provider/facility ids+names, dates and time intervals.
- Snapshots are immutable and preserved; id = hash(content + extraction timestamp), so re-saving the same extraction is a no-op,
  while a later extraction (even identical content) is a new snapshot.
- Stored availability is evidence for comparison; it NEVER authorises a booking (fresh validation required)."""
from __future__ import annotations
import csv, hashlib, json, sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Optional, Sequence
from zoneinfo import ZoneInfo
from .availability import Interval, Work, Occupied
from .hours_compare import compare_approaches

DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "availability.db"
NOT_FOR_BOOKING = "NO - stored availability is evidence only; fresh validation required before any booking"

SCHEMA = """
CREATE TABLE IF NOT EXISTS schedule_snapshots(
  snapshot_id TEXT PRIMARY KEY, content_hash TEXT NOT NULL,
  ecw_provider_id TEXT NOT NULL, provider_name TEXT, facility_id TEXT NOT NULL, facility_name TEXT,
  pto_provider_id INTEGER, pto_location_id INTEGER, mapping_status TEXT NOT NULL,
  appt_date TEXT NOT NULL, timezone TEXT NOT NULL, extracted_at TEXT NOT NULL,
  duration_min INTEGER NOT NULL, step_min INTEGER NOT NULL, lead_minutes INTEGER NOT NULL,
  all_facilities_extracted INTEGER NOT NULL, ecw_work_status TEXT NOT NULL, pto_status TEXT NOT NULL,
  snapshot_status TEXT NOT NULL, mismatch_reasons TEXT NOT NULL, timings TEXT, created_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS ix_snap_key ON schedule_snapshots(ecw_provider_id, facility_id, appt_date, extracted_at);
CREATE TABLE IF NOT EXISTS schedule_intervals(
  snapshot_id TEXT NOT NULL REFERENCES schedule_snapshots(snapshot_id),
  kind TEXT NOT NULL,            -- ecw_work|pto_work|common_work|booked|blocked|other_occupied|free_A|free_B|free_C
  facility_id TEXT NOT NULL, start_utc TEXT NOT NULL, end_utc TEXT NOT NULL, start_local TEXT NOT NULL, end_local TEXT NOT NULL,
  minutes REAL NOT NULL, UNIQUE(snapshot_id, kind, facility_id, start_utc, end_utc));
CREATE TABLE IF NOT EXISTS available_slots(
  snapshot_id TEXT NOT NULL REFERENCES schedule_snapshots(snapshot_id),
  facility_id TEXT NOT NULL, start_utc TEXT NOT NULL, end_utc TEXT NOT NULL, start_local TEXT NOT NULL, end_local TEXT NOT NULL,
  duration_min INTEGER NOT NULL,
  in_ecw INTEGER,                -- approach A  (1/0)
  in_pto INTEGER,                -- approach B  (NULL = unknown: no PTO data)
  in_common INTEGER,             -- approach C  (NULL = unknown)
  availability_status TEXT NOT NULL, status_reason TEXT NOT NULL,
  UNIQUE(snapshot_id, facility_id, start_utc));
CREATE TABLE IF NOT EXISTS approach_results(
  snapshot_id TEXT NOT NULL REFERENCES schedule_snapshots(snapshot_id), approach TEXT NOT NULL, status TEXT NOT NULL,
  working_min REAL, occupied_in_work_min REAL, free_min REAL, candidate_starts INTEGER, max_nonoverlapping INTEGER, reasons TEXT,
  UNIQUE(snapshot_id, approach));
"""


def _utc(dt: datetime) -> str: return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
def _p(s: str) -> datetime: return datetime.strptime(s, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
def _iv_rows(kind, fac, ivs, tz):
    return [(kind, str(fac), _utc(i.start), _utc(i.end), i.start.astimezone(tz).isoformat(timespec="minutes"),
             i.end.astimezone(tz).isoformat(timespec="minutes"), i.minutes) for i in ivs]


def _greedy(starts: Sequence[Interval]) -> int:
    n, last = 0, None
    for s in sorted(starts):
        if last is None or s.start >= last: n += 1; last = s.end
    return n


def make_snapshot(*, ecw_provider_id, provider_name, facility_id, facility_name, appt_date, tz: ZoneInfo, extracted_at: datetime,
                  ecw_work: Sequence[Work], occupied: Sequence[Occupied], pto_work: Optional[Sequence[Work]], pto_status: str,
                  pto_provider_id=None, pto_location_id=None, mapping_status="NONE", all_facilities_extracted: bool,
                  duration_min=20, step_min=5, lead_minutes=0, timings=None, notes: Sequence[str] = ()) -> dict:
    """Build an in-memory snapshot (no patient fields exist in the inputs). pto_work=None => PTO UNKNOWN (never 'no hours')."""
    fac = str(facility_id)
    ew = [w for w in ecw_work if w.facility_id == fac]
    pw = [w for w in pto_work if w.facility_id == fac] if pto_work is not None else None
    reasons = list(notes)
    if not ew: reasons.append("eCW working intervals missing for this facility (unknown, not a day off)")
    if pto_work is None: reasons.append(f"PTO working intervals unavailable ({pto_status}): approaches B and C UNKNOWN")
    elif not pw: reasons.append("PTO has no working intervals at this facility (unknown / facility mismatch)")
    if mapping_status != "APPROVED": reasons.append(f"provider/facility mapping status {mapping_status}")
    if not all_facilities_extracted: reasons.append("occupied intervals NOT extracted across all facilities: snapshot incomplete")
    res = compare_approaches(ew, pw or [], occupied, now=extracted_at, tz=tz, duration_min=duration_min, step_min=step_min,
                             lead_minutes=lead_minutes) if ew else None
    ivs = []
    ivs += _iv_rows("ecw_work", fac, [w.interval for w in ew], tz)
    if pw is not None:
        ivs += _iv_rows("pto_work", fac, [w.interval for w in pw], tz)
        from .hours_compare import intersect_work
        ivs += _iv_rows("common_work", fac, [w.interval for w in intersect_work(ew, pw)], tz)
    for o in occupied:
        ivs += _iv_rows(o.kind if o.kind in ("booked", "blocked") else "other_occupied", o.facility_id or "?", [o.interval], tz)
    approaches, slots = {}, {}
    if res:
        for key in "ABC":
            a = res[key]
            if a is None:
                approaches[key] = dict(status="UNKNOWN", working_min=None, occupied_in_work_min=None, free_min=None,
                                       candidate_starts=None, max_nonoverlapping=None,
                                       reasons=["no PTO data" if pw is None else "no PTO/eCW common working hours"])
                continue
            for f, v in a.free.items(): ivs += _iv_rows(f"free_{key}", f, v, tz)
            approaches[key] = dict(status=a.status, working_min=a.working_min, occupied_in_work_min=a.occupied_in_work_min,
                                   free_min=a.remaining_min, candidate_starts=len(a.start_set()),
                                   max_nonoverlapping=sum(_greedy(v) for v in a.starts.values()), reasons=a.reasons)
        dur = timedelta(minutes=duration_min)
        for key in "ABC":
            a = res[key]
            if a:
                for f, v in a.starts.items():
                    for s in v: slots.setdefault((f, s.start), {})[key] = True
        for (f, st), d in sorted(slots.items()):
            ia = 1 if d.get("A") else 0
            ib = None if pw is None else (1 if d.get("B") else 0)
            ic = None if pw is None else (1 if d.get("C") else 0)
            if ib is None: status, why = "ECW_ONLY_PTO_UNKNOWN", "available by eCW hours; PTO has no data, so cannot be cross-checked (REVIEW_REQUIRED)"
            elif ia and ib: status, why = "COMMON", "free by both eCW and PTO working hours"
            elif ia: status, why = "ECW_ONLY", "free by eCW hours; not covered by PTO working hours"
            else: status, why = "PTO_ONLY", "free by PTO hours only; outside eCW working hours (e.g. lunch gap) - REVIEW_REQUIRED"
            slots[(f, st)] = dict(facility_id=f, start=st, end=st + dur, in_ecw=ia, in_pto=ib, in_common=ic, status=status, reason=why)
    snap = dict(ecw_provider_id=str(ecw_provider_id), provider_name=provider_name, facility_id=fac, facility_name=facility_name,
                pto_provider_id=pto_provider_id, pto_location_id=pto_location_id, mapping_status=mapping_status,
                appt_date=appt_date.isoformat(), timezone=str(tz), extracted_at=_utc(extracted_at), duration_min=duration_min,
                step_min=step_min, lead_minutes=lead_minutes, all_facilities_extracted=int(bool(all_facilities_extracted)),
                ecw_work_status="OK" if ew else "MISSING", pto_status=pto_status, mismatch_reasons=reasons,
                timings=timings or {}, intervals=ivs, approaches=approaches, slots=list(slots.values()))
    snap["snapshot_status"] = "COMPLETE" if (ew and all_facilities_extracted) else "INCOMPLETE"
    return snap


def _hashes(s: dict):
    core = {k: s[k] for k in ("ecw_provider_id", "facility_id", "appt_date", "timezone", "duration_min", "step_min", "lead_minutes",
                              "pto_provider_id", "pto_location_id", "mapping_status", "pto_status", "all_facilities_extracted")}
    core["intervals"] = sorted(s["intervals"])
    ch = hashlib.sha256(json.dumps(core, sort_keys=True, default=str).encode()).hexdigest()
    sid = "s_" + hashlib.sha256((ch + s["extracted_at"]).encode()).hexdigest()[:20]
    return sid, ch


class AvailabilityStore:
    def __init__(self, path=DEFAULT_DB):
        self.path = Path(path)
        if str(path) != ":memory:": self.path.parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path)); self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON"); self.db.executescript(SCHEMA)

    def save_snapshot(self, s: dict) -> tuple[str, bool]:
        """Returns (snapshot_id, created). Re-saving the same extraction creates nothing (idempotent)."""
        sid, ch = _hashes(s)
        if self.db.execute("SELECT 1 FROM schedule_snapshots WHERE snapshot_id=?", (sid,)).fetchone(): return sid, False
        with self.db:
            self.db.execute("INSERT INTO schedule_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", (
                sid, ch, s["ecw_provider_id"], s["provider_name"], s["facility_id"], s["facility_name"], s["pto_provider_id"],
                s["pto_location_id"], s["mapping_status"], s["appt_date"], s["timezone"], s["extracted_at"], s["duration_min"],
                s["step_min"], s["lead_minutes"], s["all_facilities_extracted"], s["ecw_work_status"], s["pto_status"],
                s["snapshot_status"], json.dumps(s["mismatch_reasons"]), json.dumps(s["timings"]),
                datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")))
            self.db.executemany("INSERT OR IGNORE INTO schedule_intervals VALUES(?,?,?,?,?,?,?,?)",
                                [(sid, *r) for r in s["intervals"]])
            self.db.executemany("INSERT OR IGNORE INTO available_slots VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", [
                (sid, x["facility_id"], _utc(x["start"]), _utc(x["end"]), x["start"].astimezone(ZoneInfo(s["timezone"])).isoformat(timespec="minutes"),
                 x["end"].astimezone(ZoneInfo(s["timezone"])).isoformat(timespec="minutes"), s["duration_min"], x["in_ecw"], x["in_pto"],
                 x["in_common"], x["status"], x["reason"]) for x in s["slots"]])
            self.db.executemany("INSERT INTO approach_results VALUES(?,?,?,?,?,?,?,?,?)", [
                (sid, k, a["status"], a["working_min"], a["occupied_in_work_min"], a["free_min"], a["candidate_starts"],
                 a["max_nonoverlapping"], json.dumps(a["reasons"])) for k, a in s["approaches"].items()])
        return sid, True

    def get(self, sid) -> Optional[dict]:
        r = self.db.execute("SELECT * FROM schedule_snapshots WHERE snapshot_id=?", (sid,)).fetchone()
        return dict(r) if r else None

    def latest_complete(self, ecw_provider_id, facility_id, appt_date) -> Optional[dict]:
        r = self.db.execute("""SELECT * FROM schedule_snapshots WHERE ecw_provider_id=? AND facility_id=? AND appt_date=?
                               AND snapshot_status='COMPLETE' ORDER BY extracted_at DESC, rowid DESC LIMIT 1""",
                            (str(ecw_provider_id), str(facility_id), str(appt_date))).fetchone()
        return dict(r) if r else None

    def previous_complete(self, sid) -> Optional[dict]:
        s = self.get(sid)
        r = self.db.execute("""SELECT * FROM schedule_snapshots WHERE ecw_provider_id=? AND facility_id=? AND appt_date=?
            AND snapshot_status='COMPLETE' AND (extracted_at < ? OR (extracted_at=? AND rowid < (SELECT rowid FROM schedule_snapshots WHERE snapshot_id=?)))
            ORDER BY extracted_at DESC, rowid DESC LIMIT 1""", (s["ecw_provider_id"], s["facility_id"], s["appt_date"], s["extracted_at"], s["extracted_at"], sid)).fetchone()
        return dict(r) if r else None

    def intervals(self, sid, kind=None):
        q, a = "SELECT * FROM schedule_intervals WHERE snapshot_id=?", [sid]
        if kind: q += " AND kind=?"; a.append(kind)
        return [dict(r) for r in self.db.execute(q + " ORDER BY kind, facility_id, start_utc", a)]

    def slots(self, sid):
        return [dict(r) for r in self.db.execute("SELECT * FROM available_slots WHERE snapshot_id=? ORDER BY facility_id, start_utc", (sid,))]

    def approaches(self, sid):
        return {r["approach"]: dict(r) for r in self.db.execute("SELECT * FROM approach_results WHERE snapshot_id=?", (sid,))}

    def close(self): self.db.close()

    # ---- snapshot comparison -------------------------------------------------------------
    def diff(self, old_id, new_id) -> dict:
        o, n = self.get(old_id), self.get(new_id)
        out = {"old": old_id, "new": new_id, "status": "OK", "unknown": []}
        for k in ("ecw_provider_id", "facility_id", "appt_date", "timezone", "duration_min", "step_min", "lead_minutes"):
            if o[k] != n[k]: out["unknown"].append(f"not comparable: {k} differs ({o[k]} vs {n[k]})")
        for nm, s in (("old", o), ("new", n)):
            if s["snapshot_status"] != "COMPLETE": out["unknown"].append(f"{nm} snapshot is INCOMPLETE")
        if out["unknown"]: out["status"] = "UNKNOWN"; return out
        if o["pto_status"] != n["pto_status"]: out["unknown"].append(f"PTO status changed {o['pto_status']} -> {n['pto_status']}: PTO comparisons UNKNOWN")
        key = lambda r: (r["facility_id"], r["start_utc"], r["end_utc"])
        sets = lambda sid, kind: {key(r) for r in self.intervals(sid, kind)}
        out["working_hours_changes"] = {k: {"added": sorted(sets(new_id, k) - sets(old_id, k)), "removed": sorted(sets(old_id, k) - sets(new_id, k))}
                                        for k in ("ecw_work", "pto_work")}
        facs = lambda sid: sorted({r["facility_id"] for r in self.intervals(sid, "ecw_work")})
        out["facility_changes"] = {"old": facs(old_id), "new": facs(new_id), "changed": facs(old_id) != facs(new_id)}
        occ = lambda sid: {(r["kind"],) + key(r) for k in ("booked", "blocked", "other_occupied") for r in self.intervals(sid, k)}
        occ_o, occ_n = occ(old_id), occ(new_id)
        appeared, removed = sorted(occ_n - occ_o), sorted(occ_o - occ_n)
        out["occupied_interval_changes"] = {"appeared": appeared, "removed": removed,
            "note": "descriptive only: an interval disappearing could be a cancellation, a move/edit or a filter change; not asserted"}
        dur, ext_new = timedelta(minutes=n["duration_min"]), _p(n["extracted_at"])
        ov = lambda st, ivs: [i for i in ivs if _p(i[2]) < _p(st) + dur and _p(i[3]) > _p(st)]
        wadd, wrem = out["working_hours_changes"]["ecw_work"]["added"], out["working_hours_changes"]["ecw_work"]["removed"]
        inwork = lambda st, ws: any(_p(w[1]) <= _p(st) and _p(st) + dur <= _p(w[2]) for w in ws)
        for flag, label in (("in_ecw", "eCW (A)"), ("in_pto", "PTO (B)")):
            if flag == "in_pto" and (o["pto_status"] != "OK" or n["pto_status"] != "OK"):
                out[label] = {"status": "UNKNOWN", "reason": "PTO data missing in one or both snapshots"}; continue
            so = {(r["facility_id"], r["start_utc"]) for r in self.slots(old_id) if r[flag]}
            sn = {(r["facility_id"], r["start_utc"]) for r in self.slots(new_id) if r[flag]}
            cls = {"unchanged": sorted(so & sn), "newly_available": [], "newly_occupied": []}
            for f, st in sorted(sn - so):
                cause = ("working_hours_added" if inwork(st, wadd) else "overlapping_occupied_interval_removed" if ov(st, removed)
                         else "UNEXPLAINED_REVIEW")
                cls["newly_available"].append((f, st, cause))
            for f, st in sorted(so - sn):
                cause = ("overlapping_occupied_interval_appeared" if ov(st, appeared) else "working_hours_removed" if inwork(st, wrem)
                         else "past_cutoff" if _p(st) < ext_new + timedelta(minutes=n["lead_minutes"]) else "UNEXPLAINED_REVIEW")
                cls["newly_occupied"].append((f, st, cause))
            out[label] = {"status": "OK", **{k: v for k, v in cls.items()}}
        if out["unknown"]: out["status"] = "REVIEW_REQUIRED"
        return out

    # ---- CSV export (Excel-friendly: UTF-8 with BOM) --------------------------------------
    def export_csv(self, sid, outdir) -> list[Path]:
        s, out = self.get(sid), Path(outdir); out.mkdir(parents=True, exist_ok=True)
        base = f"{s['provider_name'] or s['ecw_provider_id']}_{s['facility_id']}_{s['appt_date']}_{sid}".replace(" ", "_").replace(",", "")
        paths = []
        def w(name, header, rows):
            p = out / f"{base}_{name}.csv"
            with open(p, "w", newline="", encoding="utf-8-sig") as f:
                cw = csv.writer(f); cw.writerow(header); cw.writerows(rows)
            paths.append(p)
        tri = lambda v: "UNKNOWN" if v is None else ("Y" if v else "N")
        w("slots", ["date", "provider", "facility_id", "facility", "start_local", "end_local", "duration_min", "in_eCW_A", "in_PTO_B", "in_common_C",
                    "status", "reason", "note", "bookable_authorization"],
          [[s["appt_date"], s["provider_name"], r["facility_id"], s["facility_name"], r["start_local"][11:16], r["end_local"][11:16], r["duration_min"],
            tri(r["in_ecw"]), tri(r["in_pto"]), tri(r["in_common"]), r["availability_status"], r["status_reason"],
            "overlapping starts are NOT independent capacity", NOT_FOR_BOOKING] for r in self.slots(sid)])
        a = self.approaches(sid)
        w("summary", ["snapshot_id", "approach", "status", "working_min", "occupied_in_work_min", "free_min", "candidate_starts",
                      "max_nonoverlapping_bookings(grid-greedy)", "reasons"],
          [[sid, {"A": "A eCW hours", "B": "B PTO hours", "C": "C common hours"}[k], v["status"], v["working_min"], v["occupied_in_work_min"],
            v["free_min"], v["candidate_starts"], v["max_nonoverlapping"], v["reasons"]] for k, v in sorted(a.items())] +
          [[], ["extracted_at_utc", s["extracted_at"]], ["timezone", s["timezone"]], ["duration/step/lead", f"{s['duration_min']}/{s['step_min']}/{s['lead_minutes']}"],
           ["mapping_status", s["mapping_status"]], ["ecw_work_status", s["ecw_work_status"]], ["pto_status", s["pto_status"]],
           ["snapshot_status", s["snapshot_status"]], ["mismatch_reasons", s["mismatch_reasons"]], ["timings", s["timings"]]])
        w("intervals", ["kind", "facility_id", "start_local", "end_local", "minutes"],
          [[r["kind"], r["facility_id"], r["start_local"], r["end_local"], r["minutes"]] for r in self.intervals(sid)])
        return paths
