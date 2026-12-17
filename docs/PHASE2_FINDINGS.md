# Phase 2 findings - eCW booked/blocked extraction (read-only, one provider)
Scope: provider 29331, facility 11 ("Pediatric Care of Austin"), Dec 14-27 2026 and 2027-01-04. No patient fields read. No API calls (IP allow-list still pending).

## Verified
| Item | Result |
|---|---|
| Provider type-ahead | typing fires `fetch-providers`; options `li` in `#resourceScheduleMyProviderClass`; selecting **reloads the whole schedule page**, 26 requests, 3.7 s. Loaders: `#dvLoading`, `#dvApptLoader`, `#extraction-loader-resource-schedule`. |
| Facility multiselect | jQuery multiple-select. Checkbox `value` = **eCW facility id** (0 = All row, 2-18). Opening/closing sends no request. **Applies on refresh and filters BOTH events and working hours** ([10] -> 0 events/0 work, [11] -> 3 events/2 work). |
| Direct date | `td.fc-day[data-date="YYYY-MM-DD"]`, 0.5-1.4 s, month roll to 2027-01 works. |
| Refresh | `button#refreshSchedule` 0.6-1.2 s (re-verified). |
| Event times | FullCalendar event data has exact `start`/`end` (moment objects) - no pixel maths needed. Extraction 6-30 ms, working hours 8 ms. |
| Geometry vs actual | Starts match; **durations don't**: 20-min appointments read as 30, a 9 h block as 9.25 h. Geometry rejected for end times (`workflow.read_schedule` stays a debugging aid only). |
| Cyan / grey layers | **Cyan = provider working hours at a facility** (`workHours` entries with resourceId+facilityId+free; Mon-Wed 08-12, 13-17 at facility 11; none Thu-Sun; Mon 12/21 again; none 12/22-27). Grey (128) 08-17 and light grey (235) are background layers without provider/facility ids; lunch shows as grey where cyan is absent. |
| Appointment durations seen | 20 and 30 min (so duration varies per appointment). |

## Not resolved (do not assume)
1. **Blocked event meaning**: Dec 14 has one `blocked` event 08:00-17:00 titled like a location note ("... in PCOA CK"), blockType "0", 0 encounters. It may be a location marker, not unavailability. Engine default treats blocks as occupying (safe); `blocked_policy="ignore"` exists but must not be used until confirmed with Cindy.
2. **Status**: `status` is a colour (#999999, #ff0000, #FFFF00) but `pStatus` was `PEN` for all; colour does not come from `pStatus`. Which statuses release a slot (cancelled/no-show/etc.) is unknown - only 4 appointments seen, none cancelled.
3. **Cross-facility conflicts**: only facility 11 events exist for this provider in the window; the cross-facility case is unit-tested but not seen live. Keep facility = All when reading so other-facility bookings are visible.
4. **5/7-day view**: `select#resourceScheduleSel4` is shown only when `selectedResource == 0` (current provider id 29331), not reachable in single-provider mode.
5. Time zone: eCW shows wall-clock times; America/Chicago is assumed for conversion (unverified).
6. Empty working time is not proven bookable (slot reservation, appointment-type rules, etc. still unknown).
7. `className` on events is empty, so classification uses `blockType` (blocked) / `pStatus` (booked) key presence - verified on 1 block and 4 appointments only.

## Timings (this machine, live)
select_provider 3.7 s | select_facilities 0.8-1.9 s | select_date 0.5-1.4 s | refresh 0.6-1.2 s | events 6-30 ms | work hours 8 ms | availability calc 0.1-4 ms.
Full cycle (date + refresh + extract + calc) ~1.5 s.

## Engine
`ecw_scheduling/availability.py`, 30 unit tests (`tests/test_availability.py`, synthetic data only) pass: multiple intervals, lunch gaps, merge/duplicates, clipping, cross-facility conflicts, past times, unknown-not-available, DST gap/fold (real elapsed minutes), configurable duration/step/blocked policy. Results carry `authorizes_booking=False` whenever input is synthetic.
