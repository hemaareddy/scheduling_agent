import sys, pathlib, json, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from attach import session
with session("step1") as (pg, snap):
    reqs = []
    pg.on("request", lambda r: reqs.append((r.method, r.url.split("?")[0].split("/")[-1])))
    box = pg.locator('th.axisTime[class^="110000"]').first.bounding_box(); col = pg.locator("td.fc-col0").first.bounding_box()
    t = time.perf_counter(); pg.mouse.dblclick(col["x"] + col["width"] / 2, box["y"] + box["height"] / 2)
    pg.wait_for_timeout(3000)
    print("settle", round(time.perf_counter() - t, 2)); print("requests:", reqs)
    print("frames:", [f.url.split("?")[0][-60:] for f in pg.frames])
    print(pg.evaluate("""()=>[...document.querySelectorAll('[role=dialog],.modal,.ui-dialog,.modal-dialog,[class*=popup i],[class*=Popup]')].filter(e=>e.offsetWidth).map(e=>[e.tagName,e.id,String(e.className).slice(0,80),Math.round(e.offsetWidth)+'x'+Math.round(e.offsetHeight)])"""))
    print("snap:", snap("after-double-click"))
