# Working-hours sources: eCW vs MyPracticePTO (UNDECIDED)

Status: **open question. No architectural change is made.** The current engine is unchanged and takes
working hours as an input, whatever their source.

## Candidate roles

| Option | Working hours from | MyPracticePTO role |
|---|---|---|
| Current plan | MyPracticePTO | Primary working-hours source |
| Candidate | eCW (`scope.workHours`, per facility) | Cross-validation of the eCW schedule (shifts, PTO) |

## What is verified (eCW)

- eCW exposes per-provider, per-facility working intervals in page data (`workHours`), 8 ms to read.
- Observed for one provider: Mon-Wed 08:00-12:00 and 13:00-17:00 at facility 11, none on other days.
- The facility filter applies to working hours as well as events.
- The data is in the same system as the bookings, so provider and facility ids need no mapping.

## What is NOT verified (MyPracticePTO)

- No API response has been seen: every request from this workstation returned 403 `ip_not_allowed`.
- The documented contract describes shift/PTO hours, with no eCW ids (mapping needs reviewed approvals).
- Unknown: whether its hours agree with eCW's `workHours`, how often it updates, whether it is
  more current than eCW (for example PTO entered but not yet in eCW).

## Comparison to run once API access is confirmed

For one authorised provider/facility/date range, compare:
1. Day coverage: days with hours in one source and not the other.
2. Interval boundaries: start/end differences, in minutes.
3. Facility attribution.
4. PTO/leave: days where PTO exists in the API but eCW still shows working hours.
5. Latency: how long after a change each source reflects it.

## Decision rule

Decide only after the comparison. Until then, disagreement between sources must be treated as
**unknown, not available**.

## Update 2026-12-15 - first live PTO evidence
- API access works (see `PTO_API_SCHEMA.md`).
- **Dasari (eCW 16835) and facilities 4/14 (Lone Star) have no counterpart in PTO** (16 providers / 5 locations, none match). A Dasari comparison is therefore impossible; PTO cannot currently serve as a working-hours source for this provider/facility. Decision remains UNDECIDED; no architectural change.
- PTO shifts look coarse (single 08:00-17:00 blocks, no lunch break), unlike eCW's 09-12 / 13-17 for Dasari.
- No PTO/leave/changes data exists yet to test exception handling.

## First live comparison - Barrera, 2026-12-16 (the only provider present in both systems)
Mapping PROPOSED (name match only, not persisted): eCW provider 29331 "BARRERA,RODOLFO CANTU" at eCW facility 11 "PCOA:Pediatric Care of Austin" <-> PTO provider 15 at PTO location 4 "Pediatric Care of Austin".
- eCW hours 08:00-12:00 + 13:00-17:00 (480 min, facility 11). PTO: one shift 08:00-17:00 (540 min), location 4. PTO exceptions/leave/data_flags/change events: none.
- Matching 480 min; eCW-only none; **PTO-only 12:00-13:00** (PTO has no lunch break). No facility discrepancy.
- eCW events: 4 booked, 0 blocked, all facility 11 (85 min inside work hours).
- Availability, 20 min / 5-min step, same occupied set (all facilities): A (eCW) 395 min remaining, 65 candidate starts; B (PTO) 455 min, 77 starts; C (intersection) 395 min, 65 starts. Common A&B 65, A-only 0, B-only 12 (starts 11:45-11:55 that run into lunch and 12:00-12:40 inside lunch). C == A here.
- Timings: PTO availability 1.2 s, changes 1.3 s; Playwright provider select 4.3 s, facilities/date/refresh ~0.8-1.0 s each, extraction ~0.01 s; calculation 5 ms.
- Candidate starts overlap (5-min step); they are not an appointment count and are not confirmed bookable.
- Evidence so far (ONE provider/day): PTO hours are a superset of eCW hours and cannot express a lunch gap, so B over-offers. Nothing here decides the source question.
- Module: `ecw_scheduling/hours_compare.py`, tests `tests/test_hours_compare.py` (10), runner `tools/compare_hours_live.py`.

## Mapping approved 2026-12-16
eCW provider 29331 / facility 11 <-> PTO provider 15 / location 4 (Barrera, Pediatric Care of Austin), stored in `config/provider_mapping.json` (loader `ecw_scheduling/provider_mapping.py`). Dasari/Lone Star remain unmapped (no PTO counterpart). Snapshots stored before approval keep their `PROPOSED_UNAPPROVED` label (immutable history).
