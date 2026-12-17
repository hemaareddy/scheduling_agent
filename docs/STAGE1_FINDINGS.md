# Stage 1 findings - scheduling screen (read-only)
Provider: the one already loaded. Facility: "All selected". No patient opened, nothing saved, writes disabled.
Evidence: docs/screenshots/stage1/ (masked), recordings/raw/dom/ (structure only), selectors in ecw_scheduling/selectors.yaml.

## Screen
- Single document `index.jsp#/.../scheduling/resourceSchedule.jsp`; grid is FullCalendar (agenda day view). **No iframe** holds the grid.
- Duplicate element ids exist (`#next`, `#prev`, `#dropdownMenu1`, `#myprovider-lookupBtn1`): always qualify by tag/parent.

## Actions, expected vs actual, timing
| Action | Selector | Result | Time |
|---|---|---|---|
| Refresh | `button#refreshSchedule` | 1x POST getEncountersJson.jsp, `#dvLoading` shown then hidden | 0.5-1.2 s (4 runs) |
| Next / prev day | `span#next` / `span#prev` | date header changes; 2x getEncountersJson | 0.66-1.25 s |
| Slot Duration 15->30->15 | `select#slotDuration` | grid cells 98->50->98, **no network request** => display only | instant |
| Facility toggle `label#dropdownMenu1` | - | toggles a hidden legacy dropdown; Esc doesn't close it, clicking again does. **Wrong control.** Visible control is the `ms-choice` multiselect (not exercised) | - |
| Idle 240 s | - | 1 getEncountersJson at ~15 s, none after | inconclusive |

## Slot representation (structure only)
- Slot cells `td.resourceSchedule` have no attributes; time = row position vs `th.axisTime` (class token HHMMSS). 15-min rows are 20 px tall.
- Booked appointment: `.fc-event.encounter`, height = duration (40 px = 2 slots) + `.statusBar.statusbar-encounter` (grey, red seen).
- Blocked: `.fc-event.blocked` + `.statusbar-block` (blue).
- `providerSchEvent` boxes are mini-calendar markers, not slots.

## Not established
- What the cyan strip and grey 12-1 pm region are, and whether white/empty cells are truly bookable.
- Meaning of encounter status colours.
- Provider type-ahead, facility multiselect, date jump, 5/7-day views (`select#resourceScheduleSel4` hidden).
- Whether the page auto-refreshes and at what interval. Do not assume displayed data is current; always refresh_schedule() before reading.
- No recorded Codegen script exists for Stage 1: actions were executed via scripted probes (tools/dry_run.py replays the verified ones).
