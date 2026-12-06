"""Run inside Firebase emulators:exec with Flask and Playwright installed."""

import json
import os
import re
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from dealwatch.providers import FileProvider
from dealwatch.store import Store
from dealwatch.web import create_app
from dealwatch.worker import Worker, unix_now


def verification_code(phone):
    host = os.environ["FIREBASE_AUTH_EMULATOR_HOST"]
    with urlopen(f"http://{host}/emulator/v1/projects/demo-dealwatch/verificationCodes", timeout=5) as response:
        codes = json.load(response)["verificationCodes"]
    return next(code["code"] for code in codes if code["phoneNumber"] == phone)


def check_fixture(db_path):
    now = unix_now()
    path = db_path.with_name("fixture.json")
    path.write_text(json.dumps([{
        "scope": {"provider": "swiggy-food", "outlet": "test-branch", "context": "basket-1"},
        "observed_at": now,
        "offers": [{
            "key": "checkout-1", "title": "Two biryanis", "eligible": True, "expires_at": now + 1800,
            "quote": {"payable_paise": 34900, "components_paise": {"checkout": 34900}},
        }],
    }]), encoding="utf-8")
    assert Worker(Store(db_path), {"swiggy-food": FileProvider(path)}).check_one()


def exercise_browser(page, address, db_path):
    phone = "+919876543210"
    page.goto(address)
    expect(page.get_by_text("Local test mode", exact=False)).to_be_visible()
    mobile = page.get_by_label("Mobile number", exact=True)
    mobile.press_sequentially(phone[3:] + "1")
    expect(mobile).to_have_value(phone[3:])
    page.get_by_role("checkbox").check()
    page.get_by_role("button", name="Send code").click(timeout=30000)
    code = page.get_by_label("Verification code")
    expect(code).to_be_visible(timeout=30000)
    code.fill(verification_code(phone))
    page.get_by_role("button", name="Verify and sign in").click()
    expect(page.get_by_role("heading", name="Phone verified")).to_be_visible(timeout=30000)

    page.get_by_label("Platform").select_option("swiggy-food")
    page.get_by_label("Restaurant branch ID").fill("test-branch")
    page.get_by_label("Variant or basket reference").fill("basket-1")
    page.get_by_label("Maximum checkout total", exact=False).fill("350")
    page.get_by_role("button", name="Save watch").click()
    expect(page.get_by_text("1 saved watch", exact=True)).to_be_visible()

    check_fixture(db_path)
    page.reload()
    expect(page.get_by_text(re.compile(r"Two biryanis.*349"))).to_be_visible(timeout=30000)
    watch = page.get_by_role("listitem").filter(has_text="test-branch")
    watch.get_by_role("button", name="Price history").click()
    expect(page.get_by_role("meter", name=re.compile(r"349"))).to_be_visible()
    watch.get_by_role("button", name="Pause").click()
    expect(watch.get_by_role("button", name="Resume")).to_be_visible()
    watch.get_by_role("button", name="Resume").click()
    expect(watch.get_by_role("button", name="Pause")).to_be_visible()

    page.get_by_role("button", name="Sign out").click()
    expect(page.get_by_role("heading", name="Sign in with your phone")).to_be_visible()
    expect(page.get_by_role("heading", name="Saved watches")).to_be_hidden()


def main():
    with TemporaryDirectory() as directory, sync_playwright() as playwright:
        db_path = Path(directory) / "browser.sqlite3"
        app = create_app(db_path, allow_emulator=True)
        with make_server("127.0.0.1", 0, app, threaded=True) as server:
            serving = Thread(target=server.serve_forever, daemon=True)
            serving.start()
            try:
                browser = playwright.chromium.launch(channel="msedge")
                try:
                    exercise_browser(browser.new_page(), f"http://127.0.0.1:{server.server_port}/", db_path)
                finally:
                    browser.close()
            finally:
                server.shutdown()
                serving.join()
    print("Edge OTP, watches, alerts, price history, pause, resume and sign-out passed.")


if __name__ == "__main__":
    main()
