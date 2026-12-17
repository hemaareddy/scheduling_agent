"""Read-only MyPracticePTO client. Key comes from PTO_API_KEY (.env), sent only in
the Authorization header, never logged. No retry on 4xx; 429 honours Retry-After once."""
import json, os, re, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path
from dotenv import dotenv_values

ENDPOINTS = ("providers", "locations", "provider-availability", "provider-availability/changes")
MIN_INTERVAL_S = 1.0          # well under the documented 60/min consumer pace


class PtoApiError(RuntimeError):
    def __init__(self, status, code):
        super().__init__(f"MyPracticePTO API error status={status} code={code}")
        self.status, self.code = status, code


def _config():
    env = {**dotenv_values(Path(__file__).resolve().parents[1] / ".env"), **os.environ}
    base, key = (env.get("PTO_API_BASE_URL") or "").strip(), (env.get("PTO_API_KEY") or "").strip()
    m = re.match(r"(https://[^/]+/api/v1)", base)
    if not m or not key:
        raise RuntimeError("PTO_API_BASE_URL / PTO_API_KEY missing or malformed in .env")
    return m.group(1), key


class PtoClient:
    def __init__(self):
        self.root, self._key = _config()
        self._last = 0.0
        self.timings = []            # (endpoint, seconds)

    def __repr__(self):              # never expose the key
        return f"PtoClient(root={self.root!r})"

    def get(self, endpoint: str, **params):
        if endpoint not in ENDPOINTS:
            raise ValueError("unknown endpoint")
        wait = MIN_INTERVAL_S - (time.monotonic() - self._last)
        if wait > 0: time.sleep(wait)
        q = urllib.parse.urlencode({k: v for k, v in params.items() if v is not None})
        req = urllib.request.Request(f"{self.root}/{endpoint}/" + (f"?{q}" if q else ""),
                                     headers={"Authorization": f"Bearer {self._key}", "Accept": "application/json"})
        t = time.perf_counter(); self._last = time.monotonic()
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                body = r.read(16_000_000)
        except urllib.error.HTTPError as e:
            code = "?"
            try: code = json.loads(e.read(5000)).get("error", {}).get("code", "?")
            except Exception: pass
            self.timings.append((endpoint, round(time.perf_counter() - t, 3)))
            raise PtoApiError(e.code, code) from None
        self.timings.append((endpoint, round(time.perf_counter() - t, 3)))
        return json.loads(body)
