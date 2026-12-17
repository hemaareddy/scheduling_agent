import sys, pathlib, json, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from ecw_scheduling import appointment_form as af
from ecw_scheduling.test_request import load
R = load("test_data/test_appointment.json"); raw = json.load(open("test_data/test_appointment.json", encoding="utf-8"))["appointment"]
def ampm(hhmm): h, m = map(int, hhmm.split(":")); return f"{(h % 12) or 12:02d}:{m:02d} {'am' if h < 12 else 'pm'}"
with sync_playwright() as p:
    pg = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[-1]
    af.start_checkbox_watch(pg)
    print("checkboxes before:", af.checkbox_state(pg))
    af.watch_step(pg, "alerts_cancel")
    print("popup:", af.handle_alerts_popup(pg, 3000, approved={"MU-OBJ-304C"}))   # authorised for this test run only
    print("patient retained:", pg.evaluate("()=>document.getElementById('ptLookup').value.length>0"), "| defaults:", af.read_defaults(pg)["start_time"], af.read_defaults(pg)["end_time"])
    print("checkboxes after popup:", af.checkbox_state(pg))
    for label, fn in (("select_visit_type", lambda: af.select_visit_type(pg, "Sick")),
                      ("set_end_time", lambda: af.set_end_time(pg, ampm(raw["end_time"]))),
                      ("fill_reason", lambda: af.fill_reason(pg, R.visit_reason))):
        af.watch_step(pg, label); r = fn(); print(label, "->", r if r else "", "| checkboxes:", af.checkbox_state(pg))
    pg.wait_for_timeout(2500)
    print("LOG of checkbox changes:", json.dumps(af.checkbox_changes(pg)))
    print("final:", af.read_defaults(pg))
    print("other popups:", pg.evaluate("()=>[...document.querySelectorAll('.modal,.bootbox')].filter(e=>e.offsetWidth).map(e=>e.id||e.className)"))
