# Steps 1-2: appointment form and patient identification (verified 2026-12-15)
Provider DASARI,VIVEKANANDA (16835), facility 4 Lone Star Pediatrics, Dec 16 2026, 11:00. No OK/Save clicked.

## Opening the form
- Refresh with All facilities -> engine revalidated 11:00 as a candidate (44 events, all facility 14) -> facility 4 selected.
- Single click on the 11:00 row: only highlights it (no request). **Double-click** opens `#newApptModal` (3.4 s).
- Requests on open: GETs (newAppointment.jsp, js/css) + POST commonController.jsp, POST getEncountersJson.jsp. No appointment-write request seen; **nothing is created until OK (`createAppointment(1)`)**. To be confirmed after Cancel by checking 11:00 stays empty.

## Auto-populated on open
Facility `LSP:Lone Star Pediatrics` (filter value follows the facility selected on the schedule), POS 11, date 12/16/2026, start 11:00 am, **end 11:15 am** (= slot grid size, NOT the requested 20 min), provider and resource DASARI,VIVEKANANDA, visit status `PEN (Pending)`. Visit type, reason empty. Provider/facility/date/start come from the clicked slot.
Mandatory (*): Patient, Facility, POS, Date, Time, Provider, Resource, Visit Type.

## Patient search
- Additional Search By: Name, SSN, DOB, Account No, Phone No, Subscriber No, Guarantor Name, Guarantor Id, Home/Work/Cell Phone, Previous Name, Medical Record No. **DOB and Account No supported.** The results panel's own select lists Name, SSN, DOB, Account No, Previous Name, MRN, Guarantor Id.
- DOB field auto-inserts slashes: typing `08/17/2018` gave `08//1/7/2018` -> "No Patient Found !". Type digits only.
- DOB 08172018: **5 patients share the DOB**, each a row (name, phone/ids, address, status). Exactly 1 matched name + account + DOB (matching done inside the page; no other patient data read).
- Status filter: Active (default) 5 rows; All 5; Inactive 0 ("No Patient Found !"). Inactive representation inferred (`.def_det` lacks class `active`) - not observed.
- Selecting the row populated the patient banner (name, DOB, age, account no, address, phone, insurance label "Self Pay", WCV status) and the **email** field. It did **not** change facility, provider, date, times, visit type, status or reason.
- Selection requests were lookups (checkUserName, getPtAddrInfo, checkIfPatientHasAlerts, ...); no appointment write.

## UNEXPECTED POPUP (left open)
After selection an orange **Alerts** modal (`#billingalert`) appeared: Global alerts empty, billing alerts empty, insurance/MU alerts none, no payment plan. Its OK is `saveChanges()` (writes alerts) and Cancel is `closeModal()`. Not dismissed; awaiting user decision.

## Not yet done
Visit type options/duration effect, reason entry, insurance detail, completed-form screenshot, Cancel check.

## Step 3 (2026-12-15)
- The Alerts popup had closed by itself before my Cancel click ran (click not executed). Main form and patient intact.
- Visit types (provider 16835): 55; only one contains "Sick": `Sick (Sick)` = {Name Sick, CodeId 373, Minutes 15, DoctorId 16835}. Visit types are per provider; configured Minutes: 15 (39 types), 10 (8), 20 (5), 30 (2), 40 (1).
- **Visit type sets the end time = start + Minutes.** Evidence: NP (20) -> 11:20; Sick (15) -> 11:15. Sick therefore gives 11:15, not 11:20.
- End time can be typed (`11:20 am`); the dropdown lists only 15-minute steps. No warning, popup or write request. Whether eCW allows a 20-min Sick visit on OK is NOT observable without OK.
- Reason accepted free text. Visit status left PEN (Pending). Selecting the visit type POSTed only getPatientInsurance (a lookup).
- Final form values: date 12/16/2026, 11:00 am-11:20 am, provider/resource DASARI,VIVEKANANDA, facility LSP:Lone Star Pediatrics, POS 11, Sick (Sick), PEN (Pending), reason = test text.
- **Side effects seen at the end:** "New PT." and "Change co-pay for this visit" (0.00) were CHECKED; both were unchecked when the form opened. Cause unknown: suspected my NP-then-Sick experiment (NP = "New Patient" type) and/or patient selection. Needs a clean re-run with a checkbox snapshot after each step.
- Cancel of the form raised "Do you want to save the changes you made to appointment?" (No / Yes). Yes would save. Left open.

## End-to-end dry run (2026-12-15, `tools/run_dry_run.py`): login -> fill -> Cancel -> logout -> close browser. OK/Save never clicked.
Login: `.env` ECW_USERNAME/ECW_PASSWORD via `tools/auto_login.py` (username step `#doctorID`/`#nextStep`, then `#passwordField`, no MFA seen). ~40 s for the whole flow after login.
Result: all fields matched test_appointment.json: date 12/16/2026, 11:00 am - 11:20 am, provider/resource DASARI,VIVEKANANDA, facility LSP:Lone Star Pediatrics, POS 11, visit type Sick (Sick) CodeId 373, status PEN (Pending), reason `Sick` (= visit type, per user 2026-12-15), diagnosis/billing/insurance untouched. Cancel -> prompt "Do you want to save the changes...?" -> **No** (verified text + buttons) -> nothing created (no event in 11:00-11:20 afterwards). Logout via avatar menu `a#jellybean-panelLink10` then browser closed.

### Checkbox root causes (watcher: 30 ms poll + last DOM event)
- **Change co-pay for this visit** ticked (0.00) when the Sick visit type is chosen. Last event = trusted mousedown on the Sick option link, not on the checkbox. Cause: eCW code `checkForClaimAndCoPay`: `ReqCopay=='0'` -> `coPayCb=true; mCoPaytext="0.00"`; `ReqClaim=='0'` -> Non-billable ticked. Sick = {ReqCopay 0, ReqClaim 1}. 23 of 55 types have ReqCopay 0; only SUR has ReqClaim 0. Application behaviour, not a selector/duplicate-id/label/keyboard problem. Encoded in `expected_checkboxes()`.
- **New PT.** was NOT ticked in the Sick-only run -> it came from the earlier NP experiment (type "New Patient"); hypothesis only, the NP test could not be repeated.
- **Patient Information window** (editable demographics + its own Save) opened once over the form. Cause: my blur-by-clicking-text on "Visit Status": after patient select the banner shifts and the click can hit the banner. Fixed: `blur_active()` (JS blur, no click); regression test forbids `get_by_text(...).click()`. Not reproduced afterwards; no data was entered there.

### Alerts popup
Appears after patient selection; content arrives late (first "no MU alerts", later MU-OBJ-304C + $0.00 balance). `wait_alert_stable()` waits for 1.5 s unchanged text. MU-OBJ-304C = known informational, approved ONLY for attended test runs (`APPROVED` set in run_dry_run.py); unattended runs must pass an empty set. Unknown/billing/insurance alerts and non-zero balances pause.

### Open items
Whether eCW accepts a 20-min Sick visit on OK (unobservable without OK); facility 4 vs 14 discrepancy unresolved; New PT. cause unconfirmed; one Track A test (`tests/session_manager::test_poll_loop_sequential_records_and_stops_on_expiry`) failed in a full-suite run (not touched, unrelated); the persistent browser closed on its own several times today (cause unknown).
