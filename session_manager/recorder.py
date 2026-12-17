"""Append-only JSONL event log + summary for session tests. Events carry
timestamps, statuses, durations and counts only: no URLs beyond a masked path,
no page text, no cookies / tokens / credentials, no patient data."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


class Recorder:
    def __init__(self, directory: Path, run_id: str | None = None):
        self.run_id = run_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        self.dir = Path(directory)
        self.dir.mkdir(parents=True, exist_ok=True)
        self.events_path = self.dir / f"{self.run_id}.events.jsonl"
        self.summary_path = self.dir / f"{self.run_id}.summary.json"
        self.events: list[dict] = []

    def emit(self, event: str, **fields) -> dict:
        rec = {"ts_utc": utcnow(), "event": event, **fields}
        self.events.append(rec)
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(rec, default=str) + "\n")
        return rec

    def write_summary(self, summary: dict) -> None:
        self.summary_path.write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")


class NullRecorder(Recorder):
    """In-memory only (library use / tests)."""

    def __init__(self):  # noqa: D107 - no files
        self.run_id = "null"
        self.events = []

    def emit(self, event: str, **fields) -> dict:
        rec = {"ts_utc": utcnow(), "event": event, **fields}
        self.events.append(rec)
        return rec

    def write_summary(self, summary: dict) -> None:
        pass
