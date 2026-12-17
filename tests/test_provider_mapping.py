import json
from ecw_scheduling.provider_mapping import lookup
def test_barrera_approved():
    assert lookup("29331", "11") == (15, {4: "11"}) and lookup(29331, 11) == (15, {4: "11"})
def test_unmapped_returns_none():
    assert lookup("16835", "4") is None and lookup("29331", "4") is None and lookup("1", "11") is None
def test_unapproved_entries_ignored(tmp_path):
    p = tmp_path / "m.json"; p.write_text(json.dumps({"entries": [{"ecw_provider_id": "1", "pto_provider_id": 2, "status": "PROPOSED",
        "facilities": [{"ecw_facility_id": "9", "pto_location_id": 3}]}]}))
    assert lookup("1", "9", p) is None
