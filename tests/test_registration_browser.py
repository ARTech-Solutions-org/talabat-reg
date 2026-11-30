import os
import tempfile
import threading
import unittest
from pathlib import Path

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from app import DEMO_KEY, ROOT, create_app


class RegistrationBrowserTest(unittest.TestCase):
    def test_two_step_registration(self):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
            app = create_app(ROOT / "demo-roster.csv", Path(temp) / "tickets.sqlite3",
                             DEMO_KEY, demo=True, secure_cookie=False)
            server = make_server("127.0.0.1", 0, app, threaded=True)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                for engine, width, motion in [("chromium", 320, "reduce"), ("webkit", 390, "no-preference")]:
                    with self.subTest(engine=engine):
                        browser = getattr(playwright, engine).launch(
                            executable_path=os.getenv(f"PLAYWRIGHT_{engine.upper()}_EXECUTABLE"))
                        try:
                            page = browser.new_page(viewport={"width": width, "height": 720}, is_mobile=True,
                                                    has_touch=True, reduced_motion=motion)
                            page.goto(f"http://127.0.0.1:{server.server_port}")
                            employee_id = page.locator("#employee-id")
                            name = page.locator("#employee-name")
                            qr = page.locator("#pass-qr")
                            expect(name).to_be_hidden()
                            employee_id.fill("unknown")
                            employee_id.press("Enter")
                            expect(page.locator("#id-error")).to_be_visible()
                            expect(name).to_be_hidden()
                            employee_id.fill("1002")
                            employee_id.press("Enter")
                            expect(name).to_be_focused()
                            page.locator("#edit-id").click()
                            expect(employee_id).to_be_focused()
                            expect(employee_id).to_have_value("1002")
                            employee_id.fill("١٠٠١")
                            employee_id.press("Enter")
                            expect(name).to_be_focused()
                            expect(employee_id).to_be_hidden()
                            name.fill("اسم مختلف")
                            name.press("Enter")
                            expect(page.locator("#ticket-error")).to_be_visible()
                            expect(qr).to_be_hidden()
                            name.fill("أحمد علي")
                            name.press("Enter")
                            expect(qr).to_be_visible()
                            source = qr.get_attribute("src")
                            self.assertTrue(source.startswith("data:image/png;base64,"))
                            self.assertEqual(source, page.locator("#pass-download").get_attribute("href"))
                            self.assertGreaterEqual(qr.evaluate("img => img.offsetWidth"), 192)
                            self.assertTrue(page.evaluate("document.documentElement.scrollWidth <= innerWidth"))
                            page.reload()
                            expect(qr).to_have_attribute("src", source)
                            expect(employee_id).to_be_hidden()
                            expect(page.get_by_text("كارتك جاهز!", exact=True)).to_have_count(0)
                            expect(page.get_by_text("كارتك مستنيك!", exact=True)).to_have_count(0)
                        finally:
                            browser.close()
            finally:
                server.shutdown()
                thread.join()
                server.server_close()
