"""Capture SonarQube UI evidence (projects list + each project's overview)."""
import os
import sys

from playwright.sync_api import sync_playwright

POC = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
out = sys.argv[1] if len(sys.argv) > 1 else os.path.join(POC, "runs", "screens")
os.makedirs(out, exist_ok=True)
pw_ = open(os.path.join(POC, "vault", "sonar-admin-password")).read().strip()

with sync_playwright() as p:
    b = p.chromium.launch()
    page = b.new_page(viewport={"width": 1400, "height": 900}, device_scale_factor=2)
    page.goto("http://localhost:9000/sessions/new")
    page.fill("#login-input", "admin")
    page.fill("#password-input", pw_)
    page.keyboard.press("Enter")
    page.wait_for_url("**/projects**", timeout=60000)
    page.wait_for_timeout(3000)
    for label in ("Close", "Dismiss"):
        for btn in page.get_by_role("button", name=label).all():
            try:
                btn.click(timeout=2000)
            except Exception:
                pass
    page.get_by_role("radio", name="All").or_(page.get_by_text("All", exact=True)).first.click()
    page.wait_for_timeout(3000)
    page.screenshot(path=os.path.join(out, "projects.png"))
    for key in ("payments-service", "genai-assistant", "inventory-api"):
        page.goto("http://localhost:9000/dashboard?id=%s&codeScope=overall" % key)
        page.wait_for_timeout(4000)
        for label in ("Dismiss", "Close"):
            for btn in page.get_by_role("button", name=label).all():
                try:
                    btn.click(timeout=1500)
                except Exception:
                    pass
        page.wait_for_timeout(800)
        page.screenshot(path=os.path.join(out, "%s.png" % key))
    b.close()
print(sorted(os.listdir(out)))
