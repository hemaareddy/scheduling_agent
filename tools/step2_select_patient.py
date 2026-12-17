import sys, json, time, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1])); sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from ecw_scheduling import appointment_form as af
from ecw_scheduling.test_request import load
from attach import session
R = load("test_data/test_appointment.json")
SAFE = ("facility","pos","date","start_time","end_time","provider","resource","visit_type","visit_status","reason")
SNAP = """()=>Object.fromEntries([...document.querySelectorAll('.modal-content input,.modal-content select,.modal-content textarea')].filter(e=>e.id&&e.offsetWidth).map(e=>[e.id,(e.type==='checkbox')?String(e.checked):String(e.value||'')]))"""
ALERT = """(red)=>{const rx=new RegExp(red.join('|'),'gi');
 return [...document.querySelectorAll('.modal,.bootbox,.ui-dialog,.swal2-popup,[role=alertdialog],[role=dialog],.toast,.alert,.information-toaster,[class*=toaster i]')]
 .filter(e=>e.offsetWidth&&e.offsetHeight).map(e=>({tag:e.tagName,id:e.id,cls:String(e.className).slice(0,60),text:(e.innerText||'').replace(/\\s+/g,' ').replace(rx,'<pt>').replace(/\\d{5,}/g,'<#>').slice(0,300)}))}"""
red = [t for t in R.patient_name.replace(",", " ").split() if len(t) > 1] + [R.dob.strftime("%m/%d/%Y"), R.dob.strftime("%m%d%Y")]
with session("step1") as (pg, snap):
    before = pg.evaluate(SNAP); modals_before = pg.evaluate(ALERT, red)
    reqs = []; pg.on("request", lambda r: reqs.append((r.method, r.url.split("?")[0].split("/")[-1])))
    t = time.perf_counter()
    af.select_verified_patient(pg, R.patient_name, R.account_number, R.dob.strftime("%m/%d/%Y"))
    pg.wait_for_timeout(4000); print("settle_s", round(time.perf_counter() - t, 2))
    print("requests:", [r for r in reqs if not r[1].split('.')[-1] in ('png','gif','css','js','woff','svg')])
    after = pg.evaluate(SNAP)
    changed = {k: (len(before.get(k, "")), len(v)) for k, v in after.items() if before.get(k) != v}
    print("changed field lengths (id: before->after):", changed)
    print("safe fields:", af.read_defaults(pg))
    print("alerts/popups before:", len(modals_before), "after:", json.dumps(pg.evaluate(ALERT, red), indent=1))
    h = pg.add_style_tag(content=af.MASK_PATIENT_CSS + " .modal-content input, .modal-content textarea { color: transparent !important; } #apptVisitTypeId,#visit-status-lookupIpt1,#reason-lookupIpt1,#Appt_startDate,[id^=time-lookup_],#provider,#resource-lookupIpt1,#idPos{color:inherit !important}")
    pg.screenshot(path="docs/screenshots/step1/04_patient-selected-masked.png"); h.evaluate("e=>e.remove()")
