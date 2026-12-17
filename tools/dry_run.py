"""Stage 1 dry run: read-only. Uses the already-authenticated persistent page.
NEVER saves; writes stay disabled."""
import sys, pathlib, time, json
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from playwright.sync_api import sync_playwright
from ecw_scheduling import workflow as w
from ecw_scheduling.safety import writes_enabled

def timed(label, fn):
    t = time.perf_counter(); r = fn(); print(f"{label:<28} {time.perf_counter()-t:5.2f}s"); return r

with sync_playwright() as p:
    page = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[0]
    print("writes enabled:", writes_enabled())
    timed("navigate_to_scheduler", lambda: w.navigate_to_scheduler(page))
    d0 = w.get_displayed_date(page); print("date:", d0)
    s = timed("read_schedule", lambda: w.read_schedule(page)); print(json.dumps(s)[:300])
    timed("refresh_schedule", lambda: w.refresh_schedule(page))
    timed("step_date(+1)", lambda: w.step_date(page, 1))
    print("date:", w.get_displayed_date(page)); print(json.dumps(w.read_schedule(page))[:300])
    timed("step_date(-1)", lambda: w.step_date(page, -1))
    assert w.get_displayed_date(page) == d0, "failed to return to start date"
    print("OK - returned to", d0)
