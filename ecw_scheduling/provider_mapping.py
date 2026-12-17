"""Approved eCW <-> MyPracticePTO identifier mapping (config/provider_mapping.json). Ids are never assumed to be shared;
only entries with status APPROVED are returned. Unknown provider/facility => None (UNKNOWN, never guessed)."""
import json
from pathlib import Path
DEFAULT = Path(__file__).resolve().parents[1] / "config" / "provider_mapping.json"

def _entries(path=DEFAULT):
    return [e for e in json.loads(Path(path).read_text(encoding="utf-8"))["entries"] if e.get("status") == "APPROVED"]

def lookup(ecw_provider_id, ecw_facility_id, path=DEFAULT):
    """-> (pto_provider_id, {pto_location_id: ecw_facility_id}) for an approved provider+facility pair, else None."""
    for e in _entries(path):
        if e["ecw_provider_id"] == str(ecw_provider_id):
            fac = [f for f in e["facilities"] if f["ecw_facility_id"] == str(ecw_facility_id)]
            if fac: return e["pto_provider_id"], {f["pto_location_id"]: f["ecw_facility_id"] for f in fac}
    return None
