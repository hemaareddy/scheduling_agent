"""Locator registry. Selectors live in selectors.yaml and are filled ONLY from
recorded/inspected evidence. Unrecorded keys raise instead of guessing."""
from pathlib import Path
import yaml

_PATH = Path(__file__).with_name("selectors.yaml")


class SelectorNotRecorded(KeyError):
    pass


def load() -> dict:
    return yaml.safe_load(_PATH.read_text(encoding="utf-8")) or {}


def get(key: str) -> dict:
    entry = load().get(key)
    if not entry or not entry.get("selector"):
        raise SelectorNotRecorded(f"'{key}' has not been recorded yet (see docs/field_mapping.md)")
    return entry


def locate(page, key: str):
    """Return a Locator, honouring an optional iframe recorded for the key."""
    e = get(key)
    scope = page.frame_locator(e["frame"]) if e.get("frame") else page
    return scope.locator(e["selector"])
