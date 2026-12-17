"""Build + store one availability snapshot from already-extracted eCW data (events extracted with ALL facilities selected)
plus PTO (approved mapping only). Shared by tools/snapshot_run.py-style callers and the dry run. Read-only."""
from __future__ import annotations
import time
from datetime import datetime, timezone
from pathlib import Path
from .availability import Work, Occupied, local_interval
from .availability_store import AvailabilityStore, make_snapshot
from .hours_compare import pto_rows_to_work
from .provider_mapping import lookup
from .pto_api import PtoClient, PtoApiError

EXPORTS = Path(__file__).resolve().parents[1] / "exports"


def take_snapshot(*, events, work_rows, provider_name, ecw_provider_id, facility_id, facility_name, day, tz, timings=None,
                  duration_min=20, step_min=5, store=None, export=True, pto_client=None):
    """events/work_rows = schedule_reader output for the selected provider/date with all facilities selected.
    Returns (snapshot_id, created, export_paths, summary dict)."""
    t0, extracted_at = time.perf_counter(), datetime.now(timezone.utc)
    wh = [x for x in work_rows if str(x.provider_id) == str(ecw_provider_id)]
    ecw_work = [Work(local_interval(day, x.start, x.end, tz), x.facility_id, x.free) for x in wh]
    occ = [Occupied(local_interval(day, e.start, e.end, tz), e.event_type, e.facility_id)
           for e in events if e.date == day.isoformat() and e.start and e.end]
    pto_work, pto_status, notes, mapping_status, pid, ploc = None, "NO_COUNTERPART_IN_PTO", [], "NONE", None, None
    m = lookup(ecw_provider_id, facility_id)
    if m:
        pid, lmap = m; mapping_status = "APPROVED"
        try:
            c = pto_client or PtoClient()
            rows = c.get("provider-availability", start_date=day.isoformat(), end_date=day.isoformat(), provider_id=pid,
                         include_unscheduled="true", page_size=500)["results"]
            pw, notes = pto_rows_to_work(rows, provider_id=pid, day=day, location_map=lmap)
            ploc = next((r["location_id"] for r in rows if r["shifts"]), None)
            pto_work, pto_status = (pw, "OK") if pw else (None, "NOT_SCHEDULED_OR_UNKNOWN")
        except PtoApiError as e:
            pto_status = f"API_ERROR_{e.status}"; notes.append(str(e))
    snap = make_snapshot(ecw_provider_id=ecw_provider_id, provider_name=provider_name, facility_id=facility_id, facility_name=facility_name,
                         appt_date=day, tz=tz, extracted_at=extracted_at, ecw_work=ecw_work, occupied=occ, pto_work=pto_work,
                         pto_status=pto_status, pto_provider_id=pid, pto_location_id=ploc, mapping_status=mapping_status,
                         all_facilities_extracted=True, duration_min=duration_min, step_min=step_min,
                         timings=dict(timings or {}, snapshot_s=round(time.perf_counter() - t0, 3)), notes=notes)
    st = store or AvailabilityStore()
    sid, created = st.save_snapshot(snap)
    files = st.export_csv(sid, EXPORTS) if export else []
    ap = st.approaches(sid)
    summary = {"status": snap["snapshot_status"], "pto_status": pto_status, "mapping": mapping_status,
               "A": ap.get("A"), "B": ap.get("B"), "C": ap.get("C"), "events": len(occ)}
    return sid, created, files, summary
