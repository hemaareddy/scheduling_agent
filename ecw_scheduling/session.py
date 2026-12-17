"""Session end: eCW LOG OUT, then close the browser. Verified live 2026-12-15 (avatar menu -> a#jellybean-panelLink10 'LOG OUT')."""
from . import appointment_form as af


def logout(page, timeout=20_000) -> str:
    """Open the avatar menu (top-left LMContainer icon) and click LOG OUT. Refuses if the appointment form or any other
    modal is open (unsaved work must be resolved by the caller). Returns the resulting page title."""
    open_modals = page.evaluate("()=>[...document.querySelectorAll('.modal,.bootbox')].filter(e=>e.offsetWidth).map(e=>e.id||e.className.slice(0,30))")
    if open_modals:
        raise af.ManualReviewRequired(f"cannot log out: modal(s) open {open_modals}")
    link = page.locator("a#jellybean-panelLink10")
    if not link.is_visible():
        page.locator("div.LMContainer").first.click()
        link.wait_for(state="visible", timeout=8000)
    link.click()
    page.wait_for_function("()=>/login/i.test(document.title)||/login/i.test(location.href)||!!document.getElementById('doctorID')", timeout=timeout)
    return page.title()


def close_browser(browser):
    """Close the whole Chromium (not just our CDP connection)."""
    try:
        browser.new_browser_cdp_session().send("Browser.close")
    except Exception:
        pass   # browser closing drops the connection
