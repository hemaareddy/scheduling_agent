"""Opt-in performance instrumentation (time.perf_counter). Changes NO behaviour: it only wraps callables at runtime.
Nothing here reads page content, patient fields or credentials - only operation names and durations.

Time is attributed EXCLUSIVELY (a parent span does not include its children), so percentages add up to 100 %.
Categories:
  active      our own Python / Playwright round-trip work
  app         waiting for eCW (loaders, responses, navigation, expect_* / wait_for_* conditions)
  artificial  fixed sleeps and typing delays we add ourselves (wait_for_timeout, press_sequentially delay, time.sleep)
  manual      human intervention (use `with REC.span("x", "manual")` around a pause)
Usage (no edits to workflow code):
    from ecw_scheduling import perf, workflow as w, appointment_form as af
    perf.instrument(af, {"open_form_at": "app", ...}); perf.patch_playwright(); ...; print(perf.REC.report())
"""
from __future__ import annotations
import functools, json, statistics, time
from contextlib import contextmanager

CATEGORIES = ("active", "app", "artificial", "manual")


class Recorder:
    def __init__(self):
        self.reset()

    def reset(self):
        self.rows: list[tuple[str, str, float, str]] = []      # (name, category, exclusive_s, phase)
        self._stack: list[list] = []                            # [name, category, start, child_time]
        self.phase = "run"
        self.t0 = time.perf_counter()

    @contextmanager
    def span(self, name: str, category: str = "active"):
        assert category in CATEGORIES, category
        frame = [name, category, time.perf_counter(), 0.0]
        self._stack.append(frame)
        try:
            yield
        finally:
            self._stack.pop()
            total = time.perf_counter() - frame[2]
            self.rows.append((name, category, max(total - frame[3], 0.0), self.phase))
            if self._stack:
                self._stack[-1][3] += total

    def add(self, name: str, category: str, seconds: float):
        """Record time that happened inside a callee we cannot wrap (e.g. a typing delay); subtracts it from the parent span."""
        self.rows.append((name, category, seconds, self.phase))
        if self._stack:
            self._stack[-1][3] += seconds

    def report(self) -> dict:
        wall = sum(r[2] for r in self.rows) or 1e-9
        ops: dict[str, dict] = {}
        for name, cat, s, _ in self.rows:
            o = ops.setdefault(name, {"operation": name, "category": cat, "calls": 0, "total_s": 0.0, "samples": []})
            o["calls"] += 1; o["total_s"] += s; o["samples"].append(s)
        out = []
        for o in sorted(ops.values(), key=lambda x: -x["total_s"]):
            s = o.pop("samples")
            out.append({**o, "total_s": round(o["total_s"], 3), "avg_s": round(o["total_s"] / o["calls"], 3),
                        "max_s": round(max(s), 3), "pct_of_total": round(100 * o["total_s"] / wall, 1)})
        by_cat = {c: round(sum(r[2] for r in self.rows if r[1] == c), 3) for c in CATEGORIES}
        return {"total_s": round(wall, 3), "by_category_s": by_cat, "operations": out}

    def dump(self, path: str):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.report(), f, indent=1)


REC = Recorder()


def instrument(module, names: dict[str, str], rec: Recorder = REC, prefix: str | None = None):
    """Wrap module.<name> for each {name: category}. Idempotent. Returns the list of wrapped names."""
    done = []
    for name, cat in names.items():
        fn = getattr(module, name)
        if getattr(fn, "_perf_wrapped", False):
            continue
        label = f"{prefix or module.__name__.rsplit('.', 1)[-1]}.{name}"

        @functools.wraps(fn)
        def wrapper(*a, __fn=fn, __label=label, __cat=cat, **k):
            with rec.span(__label, __cat):
                return __fn(*a, **k)
        wrapper._perf_wrapped = True
        setattr(module, name, wrapper)
        done.append(name)
    return done


def patch_playwright(rec: Recorder = REC):
    """Attribute fixed sleeps and typing delays to the 'artificial' category (sync API only). Idempotent."""
    from playwright.sync_api import Page, Locator
    if getattr(Page.wait_for_timeout, "_perf_wrapped", False):
        return

    orig_wait = Page.wait_for_timeout
    def wait_for_timeout(self, timeout):
        with rec.span("playwright.wait_for_timeout", "artificial"):
            return orig_wait(self, timeout)
    wait_for_timeout._perf_wrapped = True
    Page.wait_for_timeout = wait_for_timeout

    orig_type = Locator.press_sequentially
    def press_sequentially(self, text, *, delay=None, **kw):
        t = time.perf_counter()
        r = orig_type(self, text, delay=delay, **kw)
        total = time.perf_counter() - t
        art = min(total, (delay or 0) * len(text) / 1000)         # the part that is our own per-key delay
        rec.add("playwright.press_sequentially(delay)", "artificial", art)
        rec.add("playwright.press_sequentially(overhead)", "active", total - art)
        return r
    press_sequentially._perf_wrapped = True
    Locator.press_sequentially = press_sequentially
