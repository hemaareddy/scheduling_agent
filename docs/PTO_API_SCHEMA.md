# MyPracticePTO API - verified schemas (live, 2026-12-15)
Read-only GETs via `ecw_scheduling/pto_api.py`, spaced >= 1 s. Raw responses are in `test_data/pto/` (gitignored). Timings: 0.8-1.3 s per call.

| Endpoint | Filters used | Response |
|---|---|---|
| `/providers/` | page_size<=500 | `results[{provider_id, name, designation, is_active, primary_location_id, location_ids[]}]`, `next_cursor`, `history_tracked_since` |
| `/locations/` | page_size | `results[{location_id, name, timezone}]`, `next_cursor` |
| `/provider-availability/` | start_date+end_date (required), include_unscheduled, page_size | `window{}`, `results[]`, `next_cursor`, `history_tracked_since` |
| `/provider-availability/changes/` | page_size | `results[]`, `has_more`, `next_cursor`, `high_watermark_cursor`, `history_tracked_since`, `history_complete_from_start` |

Availability row: `record_id, provider_id, date, location_id, location_timezone, location_source, provider_active, schedule_status, shifts[{shift_id,start_time,end_time,start_at,end_at(with UTC offset),hours,location_source,created_at,updated_at}], original_scheduled_hours, original_hours_status, remaining_scheduled_hours, effective_available_hours, pto[], other_leave_requests[], last_modified_at, schedule_history{}, data_flags[], provider_day{remaining_scheduled_hours, location_count, overlaps_across_locations}`.

## Observed values (this tenant)
- 16 providers, 5 locations (all `America/Chicago`): 1 River Ridge Pediatrics, 2 Pediatric Center of Round Rock, 3 Pediatric Center of North Austin, 4 Pediatric Care of Austin, 5 Elgin Pediatrics.
- **No provider named Dasari and no Lone Star Pediatrics / Midlothian location exists in PTO.**
- `schedule_status` seen: SCHEDULED, NOT_SCHEDULED_OR_UNKNOWN (no shifts, location null), INACTIVE_PROVIDER (still carries shifts). 2026-12-14..20: 108 rows (37 / 68 / 3).
- Shifts are one block per row in all 108 rows (e.g. 08:00-17:00 or 08:00-12:00); each shift has an offset-bearing `start_at`, so timezone is explicit (-06:00 in December).
- PTO, other leave, data_flags: all empty for the week; changes feed: 0 events (tracked since 2026-12-07). So PTO / partial-day PTO / holiday / multi-shift representation and "does remaining exclude PTO" are **not observable in current data**; the field names (`pto`, `remaining_/effective_available_hours`) suggest it, but this is unverified.
- Pagination: keyset `next_cursor` (null when complete).
