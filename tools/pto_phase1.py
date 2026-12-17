"""Phase 1 PTO investigation (read-only GETs, secure client, >=1s spacing). Saves raw JSON under test_data/pto/ (gitignored)."""
import sys, json, pathlib, time
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ecw_scheduling.pto_api import PtoClient, PtoApiError
OUT = pathlib.Path(__file__).resolve().parents[1] / "test_data" / "pto"; OUT.mkdir(parents=True, exist_ok=True)
def shape(o, d=0):
    if isinstance(o, dict): return {k: shape(v, d+1) for k, v in o.items()} if d < 5 else "object"
    if isinstance(o, list): return [shape(o[0], d+1)] if o else []
    return type(o).__name__
c = PtoClient()
def call(name, ep, **p):
    try: d = c.get(ep, **p)
    except PtoApiError as e: print(name, "ERR", e); return None
    (OUT / f"{name}.json").write_text(json.dumps(d, indent=1)); print(f"{name}: {c.timings[-1][1]}s")
    return d
prov = call("providers", "providers", page_size=500)
print("providers:", len(prov["results"]), "next_cursor:", prov["next_cursor"], "since:", prov.get("history_tracked_since"))
locs = call("locations", "locations", page_size=500)
print("locations shape:", json.dumps(shape(locs)))
print("locations:", [(l.get("location_id"), l.get("name"), l.get("timezone")) for l in locs["results"]])
print("provider names matching DASARI:", [(p["provider_id"], p["name"], p["designation"], p["is_active"], p["primary_location_id"], p["location_ids"]) for p in prov["results"] if "dasari" in p["name"].lower()])

# --- availability / changes ---
av = call("availability_1216", "provider-availability", start_date="2026-12-16", end_date="2026-12-16", include_unscheduled="true", page_size=500)
if av:
    print("availability shape:", json.dumps(shape(av)))
    print("rows:", len(av["results"]), "next_cursor:", av.get("next_cursor"), "extra top keys:", [k for k in av if k not in ("results",)])
av2 = call("availability_week", "provider-availability", start_date="2026-12-14", end_date="2026-12-20", page_size=500)
if av2: print("week rows:", len(av2["results"]), "next_cursor:", av2.get("next_cursor"))
ch = call("changes", "provider-availability/changes", page_size=20)
if ch: print("changes shape:", json.dumps(shape(ch))); print("n:", len(ch.get("results", ch.get("events", []))), {k: v for k, v in ch.items() if not isinstance(v, list)})
