"""Run explicitly. Only ever points at the isolated test server."""

import os
import subprocess
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def exercise():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROME_PATH"))
        tab = browser.new_page(viewport={"width": 390, "height": 844})
        tab.goto("http://127.0.0.1:8693/")
        tab.get_by_text("Recent shifts", exact=True).wait_for()
        tab.get_by_role("combobox").first.click()
        tab.get_by_text("+ Add new clinic", exact=True).click()
        tab.get_by_label("Clinic name", exact=True).fill("Maple Clinic")
        tab.get_by_label("Usual hourly rate (CAD)", exact=True).fill("60")
        tab.get_by_text("Save and select clinic", exact=True).click()
        expect(tab.get_by_label("Hourly rate (CAD)", exact=True)).to_have_value("60.00")
        for label, number, expected in [("Hours", "7", "$420.00"), ("Minutes", "30", "$450.00")]:
            field = tab.get_by_label(label, exact=True)
            field.fill(number)
            field.press("Enter")
            tab.get_by_text(expected, exact=True).first.wait_for()
        tab.get_by_text("Save shift", exact=True).click()
        tab.get_by_text("Entry saved.", exact=True).wait_for()
        assert tab.evaluate("document.body.scrollWidth <= window.innerWidth")
        tab.set_viewport_size({"width": 1280, "height": 900})
        tab.reload()
        tab.get_by_text("Recent shifts", exact=True).wait_for()
        for label, check in [
            ("Hours History", "Edit"),
            ("Taxes", "Export summary"),
            ("Expenses", "Save expense"),
            ("Insights", "Work by clinic"),
            ("Settings", "Save profile"),
        ]:
            tab.get_by_text(label, exact=True).first.click()
            tab.get_by_text(check, exact=True).first.wait_for()
            expect(tab.locator('[data-testid="stException"]')).to_have_count(0)
        browser.close()


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        env = {
            k: v
            for k, v in os.environ.items()
            if k not in ("DATABASE_URL", "OWNER_EMAIL", "CLINIC_BUCKET")
        }
        env["CLINIC_DATA"] = folder
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "streamlit",
                "run",
                "app.py",
                "--server.port=8693",
                "--server.fileWatcherType=none",
            ],
            env=env,
            cwd=ROOT,
        )
        try:
            for _ in range(50):
                if server.poll() is not None:
                    raise RuntimeError("Test server exited")
                try:
                    with urlopen("http://127.0.0.1:8693/_stcore/health", timeout=1) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.25)
            exercise()
        finally:
            server.terminate()
            server.wait(timeout=12)
