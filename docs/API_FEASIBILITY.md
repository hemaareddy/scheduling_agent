# MyPracticePTO API feasibility - PRELIMINARY (documentation-based, NOT live-verified by this project)

Evidence level: **D** = from existing Data-Analytics docs/fake API (secondary copy of the contract) ; **V** = verified live by this project. Everything below is **D**: no authenticated call was made here.

## Phase 1
| # | Question | Finding |
|---|---|---|
| 1 | Docs / auth | Contract: MyPracticePTO `docs/API_V1_PROVIDER_AVAILABILITY.md` + `docs/openapi/provider_schedule_v1.yaml` (NOT on this machine). Secondary copy: `Data-Analytics/docs/PROVIDER_SCHEDULE_FIELD_MAPPING.md`. Auth: `Authorization: Bearer mpk_<8hex>_<secret>`, scope `schedule:read`; 403 = address or scope (source is IP-allow-listed). |
| 2 | Credentials in codebase | Not in this project (.env holds eCW vars only). An existing consumer is in `Data-Analytics/provider_schedule/` (`live_enabled=false`). Key lives in AWS Secrets Manager (`ecw-analytics/mypracticepto/provider-schedule-api`); that doc states this workstation's AWS identity has no Secrets Manager access. **Blocker.** |
| 4 | Params | providers: provider_id, location_id, is_active, cursor, page_size (<=500). locations: location_id, cursor, page_size. availability: start_date+end_date required (<=31 days), provider_id, location_id, include_unscheduled, cursor, page_size. changes: cursor, updated_since, provider_id, location_id, start_date, end_date, page_size. Keyset pagination (`next_cursor`). |
| 5 | Response shape | availability row: record_id (`provider:date:location`), provider_id, date (location-local), location_id, location_timezone, location_source, provider_active, schedule_status, original/remaining/effective hours, **shifts[] {shift_id,start_time,end_time,hours}**, pto[], other_leave_requests[], provider_day{}, data_flags[], last_modified_at. providers: provider_id,name,designation,is_active,primary_location_id,location_ids[]. locations: location_id,name,timezone. |
| 6 | Relationships | provider_id = MyPracticePTO employee id; location_id own ids. **No eCW id** -> provider/location matching needs reviewed approvals (existing approval files ship EMPTY). eCW showed 17 facility options in the dropdown vs 5 locations reported by the API. |
| 7 | What availability means | **Staff shift / PTO schedule (working hours).** No appointments, no slots, no booked/blocked appointment times, no bookable-slot concept appears anywhere in the contract, fake API or validators. Existing docs state "visits per available hour is never slot utilization". |
| 8 | Changes API | Gapless, commit-ordered `event_id`; entity SHIFT/LEAVE/PROVIDER/LOCATION; CREATED/UPDATED/DELETED with before/after; `occurred_at` UTC; cursor + `high_watermark_cursor`; 410 => re-bootstrap; retention >=30 days; history only from `history_tracked_since`. Direct SQL edits bypass it. Events concern shift/PTO changes, **not appointment changes**. |
| 9 | Data source / NextHealth | Source is MyPracticePTO's own planner/PTO data. No NextHealth dependency appears in these docs (only an unrelated Denials demo mentions it). Unconfirmed - ask the API owner. |
| 10 | Rate / sync | Source 120/min (owner-confirmed), consumer paces 60/min. Production verification (per docs): 16 providers, 5 locations, 100 availability rows, 0 change events. Update frequency / latency of the source: unknown. |

## Phase 2 (comparison with eCW): BLOCKED
No credential, and no approved provider/location mapping. What a comparison could cover even with access: provider identity, location, shift start/end vs eCW provider working hours, time zone (API: location-local, America/Chicago example), lunch breaks only if shifts are split. **Cannot compare**: available/occupied slots, booked appointments, appointment times - the API doesn't carry them.
Also note: my Stage 1 geometry-based slot times remain unvalidated; no comparison was run.

## Phase 3 (preliminary, from documentation only)
- C and D (API-based slot search / slot cache) are **not supported** by the documented contract - there is no slot data to search or cache.
- **A** (Playwright only) is the only option that can establish real availability; Stage 1 showed it is fast (refresh 0.5-1.2 s).
- **B** is plausible and limited: API shifts as a coarse pre-filter ("is the provider working this date/location") + Playwright for real availability and booking. Value depends on live accuracy and on eCW<->API mapping, both unverified.
- Recommendation (provisional): **A, optionally B** later. Re-evaluate after one authorized live read; do not build polling or a cache.

## Needed from you
1. Authorized way to make the read-only calls (e.g. run a `page_size=1` read of the 4 endpoints from the allow-listed host, or provision a key for this project), and approval for that.
2. Confirm the eCW provider/facility/date to compare, and who owns the provider/location mapping approvals.
3. Whether the API owner can confirm: any appointment/slot data, NextHealth dependency, source update frequency.

Disclosure: before finding the existing docs I sent 5 unauthenticated GETs to the endpoints (4 failed at TLS, 1 got no response body read). The existing docs warn repeated 401s can trigger an address block; I made no further calls.

## Live attempt (2026-12-14, one authenticated read)
- `.env` now provides `PTO_API_BASE_URL` (ends in `/api/v1/provider-availability`) and `PTO_API_KEY` (format valid; value never printed).
- Request 1 hit a wrong URL (my bug: appended a path to that base) -> 404 HTML, not an auth result.
- Request 2: `GET /api/v1/providers/?page_size=1` with Bearer key -> **403 `ip_not_allowed`**, 0.93 s. The key was accepted far enough to reach the allow-list check, but this workstation's public IP is not allow-listed.
- Stopped; no retries. Phase 1 live inspection, Phase 2 comparison remain BLOCKED until this machine's IP is allow-listed or the calls are run from an allow-listed host.
