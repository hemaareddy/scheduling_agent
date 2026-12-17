import sys, pathlib; sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from ecw_scheduling.appointment_form import classify_alert as c, classify_alert_text as clean
H = "Alerts TEST, X Aug 17, 2018 (8 yo M) Acc No. 1 "
MU = "To qualify for MU objective(OBJ-304C) it is required to capture race,ethnicity,language information."
def body(bal="", mu="This patient has no Meaningful Use alerts.", ins="This patient has no insurance alerts.", plan="This patient has no Payment Plan.", extra=""):
    return f"{H}Global Alerts Name Notes Expiry Date {extra} Billing Alerts Guarantor Balance : {bal} Insurance Alerts {ins} MU Alerts {mu} Payment Plan {plan} OK Cancel"
def test_clean(): assert c(body()) == ("clean", []) and clean(body())
def test_zero_balance_is_clean(): assert c(body("$0.00")) == ("clean", [])
def test_nonzero_balance_actionable(): assert c(body("$12.50"))[0] == "actionable"
def test_mu_known_informational(): assert c(body("$0.00", mu=MU)) == ("known_informational", ["MU-OBJ-304C"]) and not clean(body("$0.00", mu=MU))
def test_mu_plus_unknown_is_actionable(): assert c(body("$0.00", mu=MU + " Also update guardian consent."))[0] == "actionable"
def test_other_mu_text_actionable(): assert c(body("$0.00", mu="To qualify for MU objective(OBJ-999) capture X."))[0] == "actionable"
def test_global_alert_row(): assert c(body(extra="Call office before booking"))[0] == "actionable"
def test_insurance_alert(): assert c(body(ins="Insurance inactive"))[0] == "actionable"
def test_payment_plan(): assert c(body(plan="Plan: 50/month"))[0] == "actionable"
def test_garbage(): assert c("")[0] == "actionable" and c("Something else")[0] == "actionable"
def test_header_ignored():
    assert c("Alerts SMITH, JOHN Acc No. 99 " + body().split(H)[1])[0] == "clean"
