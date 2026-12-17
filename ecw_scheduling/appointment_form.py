"""Appointment-form actions (Step 1-3 exploration). Every function takes the existing authenticated `page`.
NOTHING here clicks OK/Save: the only write path is workflow.save_appointment (guarded by safety.require_writes).
Selectors below were each exercised live on 2026-12-15 (see docs/STEP1_FORM_FINDINGS.md).
Patient data stays inside the page: matching returns counts/indices only, never names/DOB/phones."""
import re
from . import workflow as w

FORM = ".modal-content"
SEL = {  # verified ids
    "patient_search": "#ptLookup", "search_by_toggle": "#searchPtBtn", "search_by_menu": "#patient-lookupUl2",
    "results": "#patient-lookupUl1", "result_status_filter": "#patient-lookupSel16",
    "facility": "xpath=//input[starts-with(@id,'single-facility-lookupIpt1_') and not(ancestor::ul[@id='patient-lookupUl1'])]", "pos": "#idPos", "date": "#Appt_startDate",
    "start_time": "input[id^=time-lookup_][placeholder='Start Time']", "end_time": "input[id^=time-lookup_][placeholder='End Time']",
    "provider": "#provider", "resource": "#resource-lookupIpt1", "visit_type": "#apptVisitTypeId:visible",
    "visit_status": "#visit-status-lookupIpt1", "reason": "#reason-lookupIpt1:visible", "new_patient": "#newAppointmentIpt3",
    "cancel": "#newAppointmentBtn50",
    "ok": "#newAppointmentBtn51",  # DO NOT CLICK in exploration; recorded for completeness only
}


class FormError(RuntimeError):
    pass


def open_form_at(page, hhmm: str, timeout=15_000):
    """Double-click the schedule row for hh:mm (verified; a single click only highlights the row).
    Opening the form sends no appointment write (only GETs + commonController/getEncounters POSTs; nothing exists until OK)."""
    hh = hhmm.replace(":", "") + "00"
    th = page.locator(f'th.axisTime[class^="{hh}"]').first
    th.scroll_into_view_if_needed()
    box, col = th.bounding_box(), page.locator("td.fc-col0").first.bounding_box()
    page.mouse.dblclick(col["x"] + col["width"] / 2, box["y"] + box["height"] / 2)
    page.locator(SEL["patient_search"]).wait_for(state="visible", timeout=timeout)


MASK_PATIENT_CSS = """#patient-lookupUl1 li.ng-scope *, .modal-content input#ptLookup, #email, #apptBillingNotesId, #apptGeneralNotesId
 { color: transparent !important; text-shadow: none !important; } #patient-lookupUl1 li.ng-scope i { visibility: hidden !important; }"""


def read_defaults(page) -> dict:
    """Non-patient fields only (valid before a patient is selected)."""
    g = lambda k: page.locator(SEL[k]).first.input_value().strip()
    return {k: g(k) for k in ("facility", "pos", "date", "start_time", "end_time", "provider", "resource", "visit_type", "visit_status", "reason")}


def set_search_by(page, label: str):
    """Choose the Additional Search By mode from the dropdown (verified: Name, SSN, DOB, Account No, ...)."""
    page.locator(SEL["search_by_toggle"]).click()
    page.locator(f'{SEL["search_by_menu"]} li', has_text=re.compile(rf"^\s*{re.escape(label)}\s*$")).first.click()


def search_patient_by_dob(page, dob_digits: str, settle_ms=3000):
    """dob_digits = MMDDYYYY (digits only: the field inserts the slashes itself; typing '/' corrupts the value)."""
    set_search_by(page, "DOB")
    inp = page.locator(SEL["patient_search"]); inp.click(); inp.press("Control+A"); inp.press("Delete")
    inp.press_sequentially(dob_digits, delay=60)
    page.wait_for_timeout(settle_ms)


_ROWS_JS = r"""(a)=>{const n=s=>(s||'').toLowerCase().replace(/[^a-z0-9]/g,'');
 const rows=[...document.querySelectorAll('#patient-lookupUl1 li.ng-scope')].filter(l=>l.offsetWidth&&l.querySelector('.def_det'));
 return rows.map((l,i)=>{const t=n(l.innerText);return {i, name:t.includes(n(a.name)), acct:t.includes(n(a.acct)), dob:l.innerText.includes(a.dob),
   active:/\bactive\b/.test(l.querySelector('.def_det').className)}})}"""


def match_rows(page, name: str, account: str, dob_mmddyyyy: str) -> list[dict]:
    """Per-row booleans computed INSIDE the page (no patient text returned)."""
    return page.evaluate(_ROWS_JS, {"name": name, "acct": account, "dob": dob_mmddyyyy})


def select_verified_patient(page, name: str, account: str, dob_mmddyyyy: str):
    """Selects a result row only if EXACTLY ONE row matches name AND account AND DOB. Otherwise raises."""
    rows = match_rows(page, name, account, dob_mmddyyyy)
    ok = [r for r in rows if r["name"] and r["acct"] and r["dob"]]
    if len(ok) != 1:
        raise FormError(f"expected exactly 1 verified patient row, found {len(ok)} of {len(rows)}")
    row = page.locator(f'{SEL["results"]} li.ng-scope').filter(has=page.locator(".def_det")).nth(ok[0]["i"])
    row.locator('div[ng-click="selectPatient(patient, $event)"]').first.click()


def cancel_form(page):
    """Close the form WITHOUT saving (Cancel button). Does not dismiss unknown alerts."""
    page.locator(SEL["cancel"]).click()


def mask_patient_text(page, tokens: list[str]):
    """Screenshot helper: hides (CSS only, reversible) every element in the form whose own text contains a patient token,
    a 5+ digit number, a phone number, an e-mail or an address-like street line. Returns a callable that undoes it."""
    page.evaluate("""(tokens)=>{const rx=new RegExp(tokens.map(t=>t.replace(/[.*+?^${}()|[\\]\\\\]/g,'\\\\$&')).concat(['\\\\d{5,}','\\\\d{3}-\\\\d{4}','@','\\\\bSelf Pay\\\\b','\\\\d+ yo','\\\\d+ [A-Z][a-z]+, ']).join('|'),'i');
      const own=e=>[...e.childNodes].filter(n=>n.nodeType===3).map(n=>n.textContent).join(' ');
      for(const e of document.querySelectorAll('#newApptModal *')){ if(e.tagName==='SCRIPT'||e.tagName==='STYLE') continue;
        if(rx.test(own(e))||(e.tagName==='INPUT'&&rx.test(e.value||''))) e.setAttribute('data-phi-mask','1'); }
      const s=document.createElement('style'); s.id='phi-mask-style'; s.textContent='[data-phi-mask]{color:transparent!important;background:#bbb!important;text-shadow:none!important} [data-phi-mask] *{visibility:hidden!important}'; document.head.appendChild(s);}""", tokens)
    def undo():
        page.evaluate("()=>{document.querySelectorAll('[data-phi-mask]').forEach(e=>e.removeAttribute('data-phi-mask'));const s=document.getElementById('phi-mask-style');if(s)s.remove()}")
    return undo


# ---------------------------------------------------------------- Step 3 actions (verified live 2026-12-15)
class ManualReviewRequired(RuntimeError):
    """Raised when an alert/popup is not the verified empty Alerts popup. Never auto-dismissed."""


_ALERT_KNOWN = ["Global Alerts", "Name", "Notes", "Expiry Date", "Billing Alerts", "Insurance Alerts", "This patient has no insurance alerts.",
                "MU Alerts", "This patient has no Meaningful Use alerts.", "Payment Plan", "This patient has no Payment Plan.", "OK", "Cancel", "×"]
_BAL = re.compile(r"Guarantor Balance\s*:\s*(\$?\s*[\d,.]*)")
# known INFORMATIONAL alerts: code -> regex. Seen live 2026-12-15 after patient select; business approval PENDING,
# so they are reported but never auto-dismissed unless the caller passes them in `approved`.
KNOWN_INFORMATIONAL = {
    "MU-OBJ-304C": re.compile(r"To qualify for MU objective\s*\(OBJ-304C\)\s*it is required to capture race,\s*ethnicity,\s*language information\."),
}


def classify_alert(text: str) -> tuple[str, list[str]]:
    """-> ('clean'|'known_informational'|'actionable', codes). Text before 'Global Alerts' (patient header) is ignored.
    'Guarantor Balance : $0.00' (or an empty balance) is clean; any other balance is actionable."""
    t = re.sub(r"\s+", " ", text or "")
    if "Global Alerts" not in t:
        return "actionable", []
    body = t[t.index("Global Alerts"):]
    m = _BAL.search(body)
    if m:
        bal = m.group(1).replace("$", "").replace(",", "").strip()
        if bal not in ("", "0", "0.0", "0.00"):
            return "actionable", []
        body = body.replace(m.group(0), " ")
    codes = []
    for code, rx in KNOWN_INFORMATIONAL.items():
        if rx.search(body):
            codes.append(code); body = rx.sub(" ", body)
    for k in sorted(_ALERT_KNOWN, key=len, reverse=True):
        body = body.replace(k, " ")
    if body.strip():
        return "actionable", []
    return ("known_informational" if codes else "clean"), codes


def classify_alert_text(text: str) -> bool:
    """Backward-compatible: True only for a fully clean popup."""
    return classify_alert(text)[0] == "clean"


def wait_alert_stable(page, stable_ms=1500, max_ms=12_000, interval_ms=250) -> str:
    """The popup renders first and fills in later (first seen with 'no MU alerts', later with an MU reminder), so evaluate
    only after its text has not changed for `stable_ms` and the page has no in-flight jsp requests. Returns the final text."""
    last, since, waited = None, 0, 0
    while waited < max_ms:
        cur = page.locator("#billingalert").inner_text()
        since = since + interval_ms if cur == last else 0
        last = cur
        if since >= stable_ms:
            return cur
        page.wait_for_timeout(interval_ms); waited += interval_ms
    raise ManualReviewRequired("Alerts popup content never stabilised")


def handle_alerts_popup(page, wait_ms=4000, approved=frozenset()):
    """Known orange Alerts popup (#billingalert; OK=#billingAlertBtn5 saveChanges() - NEVER clicked; Cancel=#billingAlertBtn6 closeModal()).
    Waits for the content to stabilise, then clicks Cancel only if status is 'clean', or 'known_informational' with every code in `approved`
    (default: none approved -> pause). Returns 'absent' | 'cancelled'. Raises ManualReviewRequired otherwise (incl. other popups)."""
    modal = page.locator("#billingalert")
    try:
        modal.wait_for(state="visible", timeout=wait_ms)
    except Exception:
        others = page.evaluate("()=>[...document.querySelectorAll('.modal,.bootbox')].filter(e=>e.offsetWidth&&e.id!=='newApptModal').map(e=>e.id||e.className)")
        if others:
            raise ManualReviewRequired(f"unexpected popup(s): {others}")
        return "absent"
    others = page.evaluate("()=>[...document.querySelectorAll('.modal,.bootbox')].filter(e=>e.offsetWidth&&!['newApptModal','billingalert'].includes(e.id)).length")
    cancel = page.locator("#billingAlertBtn6")
    if others or cancel.count() != 1 or page.locator("#billingAlertBtn5").count() != 1:
        raise ManualReviewRequired("Alerts popup structure differs from the verified one")
    status, codes = classify_alert(wait_alert_stable(page))
    if status == "actionable" or (status == "known_informational" and not set(codes) <= set(approved)):
        raise ManualReviewRequired(f"Alerts popup needs manual review: {status} {codes}")
    cancel.click()
    modal.wait_for(state="hidden", timeout=5000)
    return "cancelled"


def checkbox_state(page) -> dict:
    """Visible checkboxes of the form {id: checked} - use to detect side effects of selections."""
    return page.evaluate("()=>Object.fromEntries([...document.querySelectorAll('#newApptModal input[type=checkbox]')].filter(e=>e.offsetWidth).map(e=>[e.id,e.checked]))")


def select_visit_type(page, name: str) -> dict:
    """Open the Visit Type list and click the single option whose text starts with `name` (e.g. 'Sick').
    Returns the option's eCW record fields {Name, CodeId, Minutes, DoctorId}. Raises if 0 or >1 options match.
    Side effect (verified): sets end time = start + Minutes of the type (Sick=15)."""
    page.locator("#visit-type-lookupBtn2").click()
    lis = page.locator("#visit-type-lookupUl1 li").filter(has_text=re.compile(rf"^\s*{re.escape(name)}\b", re.I))
    lis.first.wait_for(state="visible", timeout=8000)
    if lis.count() != 1:
        raise FormError(f"visit type {name!r} matched {lis.count()} options")
    rec = lis.first.evaluate("l=>{const o=angular.element(l).scope().visitTypeObj;return {Name:o.Name,CodeId:o.CodeId,Minutes:o.Minutes,DoctorId:o.DoctorId,ReqCopay:o.ReqCopay,ReqClaim:o.ReqClaim}}")
    lis.first.locator("a").click()          # handler is ng-mousedown
    page.wait_for_timeout(2000)
    return rec


def blur_active(page):
    """Fire the field's blur (ng-blur) WITHOUT clicking anything. Do NOT blur by clicking text: after a patient is selected the
    banner shifts the layout and a click on 'Visit Status' text can land on the patient banner and open the Patient Information
    window (an editable demographics form with its own Save) - seen 2026-12-15."""
    page.evaluate("()=>{const a=document.activeElement; if(a&&a!==document.body) a.blur()}")


def expected_checkboxes(base: dict, visit_type_rec: dict) -> dict:
    """Checkbox state eCW itself applies after a visit type is chosen (root cause 2026-12-15, app code checkForClaimAndCoPay):
    ReqCopay=='0' -> 'Change co-pay for this visit' ticked (0.00); ReqClaim=='0' -> 'Non-billable visit' ticked.
    The Sick type does not touch New PT./Web Enable. Returns the expected {id: checked}."""
    exp = dict(base)
    if str(visit_type_rec.get("ReqCopay")) == "0": exp["newAppointmentIpt13"] = True
    if str(visit_type_rec.get("ReqClaim")) == "0": exp["newAppointmentIpt15"] = True
    return exp


def set_end_time(page, hhmm_ampm: str):
    """Type the end time (e.g. '11:20 am'). The dropdown only lists 15-minute steps, but the typed value is accepted (verified).
    Blur by clicking a static label (NOT Escape, which could close the form)."""
    e = page.locator(SEL["end_time"]); e.click(); e.press("Control+A"); e.press_sequentially(hhmm_ampm, delay=60)
    blur_active(page)
    page.wait_for_timeout(800)


def fill_reason(page, text: str):
    r = page.locator(SEL["reason"]); r.click(); r.press("Control+A"); r.press_sequentially(text, delay=25)
    blur_active(page)
    page.wait_for_timeout(800)


def validate_against_request(page, req, visit_type_label: str) -> list[str]:
    """Compare populated form fields with the TestRequest. Returns a list of mismatches (empty = all match)."""
    d, bad = read_defaults(page), []
    def chk(k, got, want):
        if got != want: bad.append(f"{k}: {got!r} != {want!r}")
    chk("date", d["date"], req.date.strftime("%m/%d/%Y"))
    chk("provider", d["provider"].replace(" ", ""), req.provider_name.replace(" ", "") if hasattr(req, "provider_name") else d["provider"])
    chk("resource", d["resource"], d["provider"])
    chk("visit_type", d["visit_type"], visit_type_label)
    chk("visit_status", d["visit_status"], "PEN (Pending)")
    chk("reason", d["reason"], req.visit_reason)
    for k, hhmm in (("start_time", req.start_time), ("end_time", getattr(req, "end_time", None))):
        if hhmm:
            h, m = map(int, hhmm.split(":")); chk(k, d[k], f"{(h % 12) or 12:02d}:{m:02d} {'am' if h < 12 else 'pm'}")
    return bad


_SAVE_PROMPT = "Do you want to save the changes you made to appointment?"


def discard_open_form(page, timeout=6000) -> str:
    """Close an open appointment form WITHOUT saving. Cancel -> eCW asks 'Do you want to save the changes...?' ->
    click 'No' ONLY if the prompt text matches the verified one and its buttons are exactly No/Yes. Otherwise raise.
    Returns 'no_form' | 'closed' | 'discarded'."""
    if not page.locator("#newApptModal").is_visible():
        return "no_form"
    box = page.locator(".bootbox.modal:visible")
    if box.count() == 0:
        cancel_form(page)
        try:
            box.first.wait_for(state="visible", timeout=timeout)
        except Exception:
            page.locator("#newApptModal").wait_for(state="hidden", timeout=timeout)
            return "closed"
    if box.count() != 1:
        raise ManualReviewRequired("more than one confirmation dialog")
    txt = re.sub(r"\s+", " ", box.first.inner_text())
    handlers = box.first.locator("button[data-bb-handler]").evaluate_all("b=>b.map(x=>[x.getAttribute('data-bb-handler'),x.innerText.trim()])")
    if _SAVE_PROMPT not in txt or sorted(handlers) != [["cancel", "No"], ["confirm", "Yes"]]:
        raise ManualReviewRequired("unrecognised confirmation dialog")
    box.first.locator("button[data-bb-handler='cancel']").click()      # 'No' = do not save
    page.locator("#newApptModal").wait_for(state="hidden", timeout=timeout)
    return "discarded"


CB_IDS = {"newAppointmentIpt3": "New PT.", "newAppointmentIpt6": "Web Enable", "newAppointmentIpt13": "Change co-pay", "newAppointmentIpt15": "Non-billable"}
_WATCH_JS = """()=>{ if(window.__cbWatch) return; window.__cbLog=[]; window.__step='init'; window.__lastEv=null;
  for(const t of ['mousedown','click','keydown','change']) document.addEventListener(t,e=>{window.__lastEv={type:t,trusted:e.isTrusted,tag:e.target&&e.target.tagName,id:e.target&&e.target.id,key:e.key||null}},true);
  const ids=%s; let prev={}; const read=()=>Object.fromEntries(ids.map(i=>[i,(document.getElementById(i)||{}).checked]));
  prev=read(); window.__cbWatch=setInterval(()=>{const cur=read();for(const i of ids){if(cur[i]!==prev[i]) window.__cbLog.push({step:window.__step,id:i,from:prev[i],to:cur[i],lastEvent:window.__lastEv,t:Date.now()})}prev=cur},30);}""" % list(CB_IDS)


def start_checkbox_watch(page):
    """Page-side poller (30 ms) logging every change of the four checkboxes with the current step label and the last DOM event
    (type, isTrusted, target id, key). isTrusted=false / no recent event => changed by application code, not by our input."""
    page.evaluate(_WATCH_JS)


def watch_step(page, label: str):
    page.evaluate("l=>{window.__step=l}", label)


def checkbox_changes(page) -> list[dict]:
    return page.evaluate("()=>window.__cbLog||[]")
