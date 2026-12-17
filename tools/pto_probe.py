"""One-shot probe: prints status/timing/SCHEMA (field names+types) only - no values,
so no provider names. Stops at the first error."""
import sys, json, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ecw_scheduling.pto_api import PtoClient, PtoApiError

def shape(o, d=0):
    if isinstance(o, dict): return {k: shape(v, d+1) for k, v in o.items()} if d < 4 else "object"
    if isinstance(o, list): return [shape(o[0], d+1)] if o else []
    return type(o).__name__

c = PtoClient(); print(c)
try:
    d = c.get("providers", page_size=1)
    print("providers OK", c.timings[-1]); print(json.dumps(shape(d), indent=1))
except PtoApiError as e:
    print("STOPPED:", e)
