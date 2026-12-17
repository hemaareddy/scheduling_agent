# Availability storage (SQLite, local)
Module `ecw_scheduling/availability_store.py`; DB `data/availability.db` and CSVs in `exports/` (both gitignored). No prior storage existed.
Tables: `schedule_snapshots` (one per extraction; immutable), `schedule_intervals` (ecw_work, pto_work, common_work, booked, blocked, other_occupied, free_A/B/C), `available_slots` (candidate starts with in_ecw/in_pto/in_common, NULL = UNKNOWN), `approach_results` (A/B/C totals, status, reasons).
- No patient data: inputs are provider/facility ids+names, dates, intervals only (test asserts no patient-like columns). Event status codes are not stored.
- snapshot_id = hash(content + extraction time): re-saving the same extraction is a no-op; a later extraction is a new snapshot. History is never overwritten.
- `latest_complete(provider, facility, date)`; COMPLETE = eCW hours present AND events extracted with all facilities selected.
- `diff(old, new)`: working-hours / facility / occupied-interval changes; slots unchanged / newly_available / newly_occupied with a cause (`overlapping_occupied_interval_appeared|removed`, `working_hours_added|removed`, `past_cutoff`, else `UNEXPLAINED_REVIEW`). Never says "booked/cancelled". Incomplete snapshots or different params => UNKNOWN; missing PTO => PTO comparison UNKNOWN.
- Candidate starts overlap: `max_nonoverlapping` (greedy on the grid) is reported beside the start count; neither is booking capacity.
- Stored data NEVER authorises a booking (CSV column `bookable_authorization`).
Runner: `tools/snapshot_run.py` (manual, read-only, no polling). Tests: `tests/test_availability_store.py` (14).
