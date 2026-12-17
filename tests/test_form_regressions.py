import sys, pathlib, re; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ecw_scheduling import appointment_form as af
BASE = {"newAppointmentIpt3": False, "newAppointmentIpt6": False, "newAppointmentIpt13": False, "newAppointmentIpt15": False}
def test_sick_expects_copay_only():
    exp = af.expected_checkboxes(BASE, {"Name": "Sick", "ReqCopay": "0", "ReqClaim": "1"})
    assert exp == {**BASE, "newAppointmentIpt13": True}
def test_surgery_expects_nonbillable():
    assert af.expected_checkboxes(BASE, {"ReqCopay": "1", "ReqClaim": "0"})["newAppointmentIpt15"] is True
def test_new_pt_and_web_enable_never_expected():
    e = af.expected_checkboxes(BASE, {"ReqCopay": "0", "ReqClaim": "0"})
    assert e["newAppointmentIpt3"] is False and e["newAppointmentIpt6"] is False
def test_no_text_clicks_in_form_actions():
    """Regression: clicking static text to blur opened the Patient Information window. No get_by_text(...).click() allowed."""
    src = pathlib.Path(af.__file__).read_text(encoding="utf-8")
    assert not re.search(r"get_by_text\([^)]*\)[^\n]*\.click\(", src)
def test_ok_never_clicked():
    src = pathlib.Path(af.__file__).read_text(encoding="utf-8")
    assert 'SEL["ok"]' not in src.replace('"ok": "#newAppointmentBtn51"', '') and "newAppointmentBtn51" not in re.sub(r'"ok": "#newAppointmentBtn51".*', '', src)
    assert "billingAlertBtn5" in src and not re.search(r"billingAlertBtn5\"\)\.click", src)
