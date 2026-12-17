import time, types
from ecw_scheduling.perf import Recorder, instrument


def test_exclusive_attribution_sums_to_wall():
    r = Recorder()
    with r.span("outer", "active"):
        time.sleep(0.02)
        with r.span("inner", "artificial"):
            time.sleep(0.05)
    rep = r.report()
    ops = {o["operation"]: o for o in rep["operations"]}
    assert ops["inner"]["total_s"] >= 0.045 and ops["outer"]["total_s"] < 0.045     # parent excludes child time
    assert abs(sum(o["pct_of_total"] for o in rep["operations"]) - 100) < 0.5


def test_instrument_wraps_once_and_preserves_result():
    r = Recorder(); m = types.SimpleNamespace(__name__="pkg.mod", f=lambda x: x + 1)
    assert instrument(m, {"f": "app"}, rec=r) == ["f"] and instrument(m, {"f": "app"}, rec=r) == []
    assert m.f(1) == 2 and r.report()["operations"][0]["operation"] == "mod.f" and r.report()["operations"][0]["calls"] == 1


def test_add_removes_time_from_parent():
    r = Recorder()
    with r.span("p", "active"):
        t = time.perf_counter(); time.sleep(0.03); r.add("typing", "artificial", time.perf_counter() - t)
    ops = {o["operation"]: o for o in r.report()["operations"]}
    assert ops["typing"]["category"] == "artificial" and ops["p"]["total_s"] < 0.01
