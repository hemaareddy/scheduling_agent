"""Passive: log scheduler-related network requests with no interaction."""
import time, re, sys
from playwright.sync_api import sync_playwright
dur = int(sys.argv[1]) if len(sys.argv) > 1 else 240
with sync_playwright() as p:
    pg = p.chromium.connect_over_cdp("http://127.0.0.1:9222").contexts[0].pages[0]
    t0 = time.time(); log = []
    pg.on("request", lambda r: log.append((round(time.time()-t0), r.method, re.sub(r"[?#].*$","",r.url).split("/")[-1])) if r.resource_type in ("xhr","fetch") else None)
    pg.wait_for_timeout(dur*1000)
    print("window_s", dur, "xhr/fetch requests:", len(log))
    from collections import Counter
    print(Counter(x[2] for x in log).most_common(10))
    print("first 15:", log[:15])
