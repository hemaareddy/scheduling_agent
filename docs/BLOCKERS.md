# Blockers / unresolved (after Stage 1)
1. Availability semantics: how bookable empty slots are shown (cyan/grey regions, white cells) - need to hover/click an empty slot (Stage 2, needs authorized test slot).
2. Provider/facility/date selection controls not yet exercised (need a provider + facility to select; asked only when we reach that step).
3. Auto-refresh interval unknown (1 request in 240 s idle). Track A should measure over a longer window.
4. Slot Duration may be a saved user preference: reset to 15 after testing; confirm it does not persist server-side.
5. Duplicate DOM ids force tag/parent-scoped selectors (fragile if eCW updates).
6. Screenshots: masking hides text in events only; review before sharing anything.
7. Appointment duration vs visit type, mandatory fields, insurance, save alerts: Stages 2+.
