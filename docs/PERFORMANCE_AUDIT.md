# Performance audit (Phases 1-2) - 2026-12-16
Status: **read-only audit. No workflow behaviour changed.** Only additions: `ecw_scheduling/perf.py` (opt-in, wraps functions at runtime) and `tests/test_perf.py`.
`allow_save` stays false; no appointment was created; no eCW session was opened for this audit (no browser was running on CDP 9222).

## Evidence labels
- **MEASURED** - recorded by earlier runs (`data/availability.db` timings, `logs/session_test/*.events.jsonl`, `docs/*FINDINGS.md`).
- **CODE** - a constant in the source (a fixed sleep or typing delay). It is an exact *minimum* the code spends, not an estimate of elapsed time.
- **UNMEASURED** - exists in the flow, nothing recorded. Not estimated here.

## 1. The central finding: the repo cannot account for 2-3 minutes
`docs/STEP1_FORM_FINDINGS.md` records the full dry run (`tools/run_dry_run.py`, login-free part) at **~40 s MEASURED (2026-12-15)**. You report 2-3 min. So **~80-140 s is not explained by anything recorded in this repo.** Two things are likely behind it, and I have not confirmed either:
1. **Steps that are not in this codebase.** Insurance Info popup open/load/inspect/return, appointment-duration adjustment as a separate step, and save + verification have no implementation here (`workflow.check_insurance`, `validate_form`, `save_appointment`, `verify_appointment_created` raise `NotImplementedError`; `selectors.yaml: insurance_panel` is null). If the 2-3 min run uses a newer copy, I need it; the repo has no commits, so I cannot diff.
2. **Cold-start work outside the timed dry-run body**: browser launch + login + schedule-UI load (the script waits up to 90 s for it) + logout + browser close.

I will not guess a split. Run the instrumented flow once (section 5) and the gap will be attributed per operation.

## 2. MEASURED data we do have
| Operation | Value | Source |
|---|---|---|
| Playwright start + browser launch + context/page | 1.8 s, 3.1 s (2 runs) | session_manager events |
| First navigation to base URL (cold) | 9.6 s, 9.7 s | session_manager events |
| Auth/session validation | 28 ms | session_manager events |
| Manual login wait | 40.2 s (human) | session_manager events |
| Provider switch (`select_provider`) | 3.3-6.5 s, median 5.6 s (n=5) | availability.db |
| Facility -> All | 0.61-1.01 s (n=8) | availability.db |
| Date select | 0.38-0.92 s (n=8) | availability.db |
| Schedule refresh | 0.58-1.61 s (n=8) | availability.db |
| Event extraction / work-hours extraction | 10-40 ms / ~10 ms | availability.db |
| PTO API call | 0.87-1.37 s (n=6) | availability.db |
| Availability calculation | 4-9 ms | availability.db |
| Whole snapshot step (calc + PTO + SQLite + 3 CSV exports) | 1.26-2.34 s (n=3) | availability.db |
| Form open (double-click -> `#ptLookup` visible) | 3.4 s (n=1) | STEP1_FORM_FINDINGS |
| Whole dry run after login | ~40 s (n=1) | STEP1_FORM_FINDINGS |

Takeaway: **schedule reading/availability is cheap once the provider is loaded (~3.4 s)**. Extraction (10-40 ms) and calculation (<10 ms) are irrelevant to latency; the cost is eCW round trips and fixed sleeps.

## 3. Operation table (the Phase 1 report)
"Fixed wait" = CODE constants (`artificial`). Everything else is application response (`app`) or active processing. Percent-of-total is **left blank until the instrumented run**; it cannot be computed honestly from the above.

| Operation (code) | Calls | MEASURED | Fixed wait in code (artificial) | Why it is slow | Optimization | Risk |
|---|---|---|---|---|---|---|
| Browser init + context (`SessionManager.start`) | 1 cold, 0 warm | 1.8-3.1 s | - | Chromium launch | Persistent browser, never relaunch | Low |
| First navigation (cold) | 1 cold | 9.6-9.7 s | - | eCW cold load | Persistent session; keep page on Resource Schedule | Low |
| Login (`auto_login.py`) | cold only | UNMEASURED | 2.5 s + 6.0 s sleeps | Fixed sleeps after each login step | Condition waits on next field / app shell | Low |
| Schedule UI ready (`run_dry_run`) | 1 | UNMEASURED | up to 90 s wait | Waiting for provider input | Already condition-based | - |
| Form cleanup (`discard_open_form`) | 1 | UNMEASURED | - | | Keep | - |
| Provider selection | 0-1 | 3.3-6.5 s | typing 50 ms x name length (18 chars = 0.9 s) | Full schedule reload (26 requests) | Skip when already loaded (already done); cache; avoid cross-provider switching in the booking path | Low / Med (switch cost is eCW's) |
| Facility -> All | 1 | 0.6-1.0 s | - | jQuery multiselect + DOM ops | Skip if already "All selected" (partly done) | Low |
| Date selection | 1 | 0.4-0.9 s | 150 ms per month roll | mini-calendar click + reload | Skip if date already displayed | Low |
| Schedule refresh #1 | 1 | 0.6-1.6 s | - | POST getEncountersJson | Required for live data | - |
| Event + hours extraction | 1 | 10-50 ms | - | - | None needed | - |
| PTO API | 0-1 | 0.9-1.4 s | `MIN_INTERVAL_S=1.0` only on 2nd+ call per client | Network, sequential with UI | Run in a worker thread while UI proceeds; cache by (provider, date) | Low |
| Availability calc | 1 | <10 ms | - | - | None | - |
| Availability DB write + CSV exports | 1 | part of 1.26-2.34 s snapshot step | - | SQLite + 3 CSV files written on every run (`export=True`) | Exports only in DEBUG; write off the hot path | Low |
| Facility -> specific + Refresh #2 | 1+1 | UNMEASURED (not recorded in the dry-run timings; the all-facility values above are a different call) | - | Second filter+reload needed so the form inherits facility | Keep initially; revisit (Med) | Med |
| Form open (double-click) | 1 | 3.4 s | - | newAppointment.jsp + commonController + getEncountersJson | Eager-wait on the actual ready signal (already waits `#ptLookup`) | Low |
| Alerts popup #1 | 1 | UNMEASURED | 1.5 s (timeout burned when popup absent; >=1.75 s when present) | Absence can only be proven by waiting | Tie to the request that triggers it | Med |
| Patient search (DOB) | 1 | UNMEASURED | 8 digits x 60 ms = 0.48 s **+ 3.0 s `settle_ms`** | Blind settle after typing | Wait for result rows / "No Patient Found" / response; drop key delay to ~10-20 ms | Low |
| Identity verification (`match_rows`) | 1 | UNMEASURED (1 evaluate) | - | One DOM evaluate | None | - |
| Patient select | 1 | UNMEASURED | - | lookups after click | - | - |
| Alerts popup #2 | 1 | UNMEASURED | **>=1.5 s stability hold + 250 ms polls (1 round trip each)**, up to 8 s | Content fills in late (documented) | Wait on `checkIfPatientHasAlerts` response + render, then require 1 confirmation read | Med (correctness-critical) |
| Visit type select | 1 | UNMEASURED | **2.0 s sleep** after click | Blind wait for `getPatientInsurance` | `expect_response(getPatientInsurance)` + end-time field changed | Low |
| Duration/end-time adjust | 1 | UNMEASURED | 8 chars x 60 ms + **0.8 s** | Blind blur wait | Wait for field value commit | Low |
| Visit reason entry | 1 | UNMEASURED | 4 chars x 25 ms + **0.8 s** + **2.5 s** in `run_dry_run` | Blind waits to catch late checkbox side effects | Replace with "no in-flight requests + two identical checkbox reads"; keep the 30 ms watcher | Med |
| Alerts popup #3 | 1 | UNMEASURED | **1.0 s** timeout burned when absent | | As #1 | Med |
| Insurance Info popup open/load/inspect/return | - | **not implemented in repo** | - | - | Cannot assess | - |
| Final form validation (`read_defaults` + checks) | 1 | UNMEASURED | - | ~10 sequential `input_value()` round trips | One `evaluate` returning all fields | Low |
| Screenshot + PHI masking | 1 | UNMEASURED | - | `mask_patient_text` walks every `#newApptModal *` and runs a regex | DEBUG only | Low |
| Cancel/discard + refresh + re-read | 1 | UNMEASURED | - | Verifies nothing was created (kept for dry runs) | Keep in dry runs only | - |
| Logout + browser close | 1 | UNMEASURED | - | Whole session torn down per run | Warm path: no logout | Low |
| Appointment save + verification | - | **UNMEASURED (no authorization)** | - | - | - | - |

### Fixed waits in the form phase (CODE, exact minimums, one patient, Sick visit type)
`3.48 (DOB: 0.48 type + 3.0 settle) + 2.0 (visit type) + 1.28 (end time) + 0.9 (reason) + 2.5 (extra reason sleep) + ~1.5 (alert #1) + >=1.75 (alert #2) + 1.0 (alert #3)` = **~14.4 s of waiting that is not tied to any eCW condition.** This is a floor; real elapsed time is higher because each poll/click also costs a round trip.

Plus `wait_alert_stable` makes a Playwright round trip every 250 ms (`inner_text`), and `read_defaults` makes ~10 more.

### Cold vs warm
- **Cold**: browser init 1.8-3.1 s + first navigation 9.6 s + login (UNMEASURED; >=8.5 s of sleeps) + schedule UI load (UNMEASURED) = **>=20 s MEASURED+CODE before the first booking step**, excluding the human login wait.
- **Warm**: provider already loaded -> pre-form phase ~3.4 s MEASURED, then form phase.
- Headed vs headless: `SessionManager` supports `headless`; eCW behaviour headless is UNTESTED. Not assumed equal.

## 4. Prioritised optimization plan (NOT implemented; awaiting your approval)
Expected saving is stated only where it comes from a CODE constant or MEASURED value; everything else is "TBD by instrumentation".

### Low risk (do first)
| # | Change | Expected saving | Safety note |
|---|---|---|---|
| L1 | Persistent authenticated browser/page; no per-run launch, login, logout, close | cold 20 s+ -> 0 on warm runs (MEASURED+CODE) | Session validity check stays (28 ms) |
| L2 | `search_patient_by_dob`: replace 3.0 s settle with wait for result rows or the "No Patient Found" marker; key delay 60 -> ~15 ms | ~3.0 s + ~0.4 s | Identity check (name+account+DOB, exactly one row) untouched |
| L3 | `select_visit_type`: replace 2.0 s sleep with `expect_response(getPatientInsurance)` + end-time commit | up to ~2.0 s | Checkbox watcher + `expected_checkboxes` stay |
| L4 | `set_end_time` / `fill_reason`: replace 0.8 s sleeps with value-committed check; key delay reduction | ~1.6 s + ~0.7 s | Same validation |
| L5 | PTO call in a worker thread concurrent with UI (HTTP only, no shared Playwright page) | 0.9-1.4 s | Read-only; snapshot join before slot revalidation |
| L6 | CSV exports and PHI-mask screenshot only in DEBUG mode; DB write off hot path | part of 1.3-2.3 s | STANDARD mode keeps SQLite snapshot |
| L7 | `read_defaults` single `evaluate` | ~10 round trips -> 1 | Same fields compared |
| L8 | Skip provider/facility/date re-selection when current state matches (partly present) | 0-6.5 s depending on case | Always verify state before skipping |
| L9 | Wire `perf.py` into `run_dry_run` (new runner, existing script untouched) | measurement only | Adds no waits |

### Medium risk (needs benchmark + regression tests first)
| # | Change | Expected saving | Risk |
|---|---|---|---|
| M1 | Alerts popups #1-#3: key on the triggering response + render instead of 1.0-1.5 s absence timeouts and the 1.5 s hold | up to ~4 s | Alerts load late (documented). Must keep "require stable content" semantics, only change how stability is detected. |
| M2 | Remove the extra 2.5 s reason sleep in favour of in-flight-request + double-read checkbox verification | ~2.5 s | This sleep exists to catch late checkbox side effects (New PT/co-pay) |
| M3 | Single facility selection + single refresh instead of All -> specific | TBD by instrumentation | Cross-facility conflict visibility is why All is used first; revalidate via the all-facilities event read already taken |
| M4 | Collapse repeated waits into `expect_response` | variable | Needs per-step request evidence |

### High risk (design only; do not implement without a separate decision)
| # | Change | Why high risk |
|---|---|---|
| H1 | Background availability extraction on a second page/session | **eCW concurrent-session behaviour is unverified.** A second page in the same context shares the login but may share the Resource Schedule/provider state; a second login may invalidate the first. Must be tested on a non-production-critical window before any use. |
| H2 | Reusing one form page for back-to-back bookings (no reload) | Stale state/checkbox carry-over; needs a clean-form assertion per booking |
| H3 | Direct date/provider jumps, skipping the schedule refresh before booking | Live revalidation must remain; skipping it risks double booking |
| H4 | Parallel steps on the booking page | **Prohibited** by your constraints (dependent UI ops on one page) |

Not on the table: calling eCW write endpoints directly; removing alert-loading, identity, insurance or live-availability checks; continuous polling.

## 5. What I need from you to finish Phase 1 with real numbers
1. **Authorise one instrumented read-only dry run** (attended, `allow_save=false`, Cancel + "No" path, approved test patient) against your existing authenticated browser. I will not log in or launch a browser on my own. How to run: `perf.patch_playwright()` + `perf.instrument(...)` around the existing `tools/run_dry_run.py` flow, then `perf.REC.dump(...)`. Tell me whether to run it cold (fresh browser + login) and warm, and how many repeats.
2. **The code/timing of the 2-3 min run**: is it the same `tools/run_dry_run.py`, or a newer script with the insurance popup? If newer, point me to it.
3. Do you want the instrumented runner as a **new** file (`tools/perf_dry_run.py`) so `run_dry_run.py` stays untouched? (My recommendation.)

## 6. Safety/regression coverage already in place
`tests/test_form_regressions.py`, `test_alert_classifier.py`, `test_availability*.py`, `test_provider_mapping.py` (plus the new `test_perf.py`, 3 tests passing; `test_form_regressions`, `test_alert_classifier` and `test_perf` ran green together: 18 + 3). The live-form behaviours (checkbox side effects, alerts, identity) have **no automated tests that run against a mock form**; L2-L4 and M1-M2 need either a mock eCW page or an attended run as their regression evidence. Phase 4 will add that before any change.
