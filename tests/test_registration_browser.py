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
                            page.add_init_script("""
                                const scene = document.createElement('canvas');
                                scene.width = scene.height = 320;
                                const ctx = scene.getContext('2d');
                                ctx.fillStyle = 'orange';
                                ctx.fillRect(0, 0, 320, 320);
                                const track = { stop() {}, addEventListener() {} };
                                const stream = { active: true, getTracks: () => [track], getVideoTracks: () => [track] };
                                Object.defineProperties(HTMLVideoElement.prototype, {
                                  srcObject: { get() { return this.testStream; }, set(value) { this.testStream = value; } },
                                  readyState: { get: () => 4 },
                                  videoWidth: { get: () => 320 },
                                  videoHeight: { get: () => 320 },
                                  play: { value: async () => {} },
                                });
                                const drawImage = CanvasRenderingContext2D.prototype.drawImage;
                                CanvasRenderingContext2D.prototype.drawImage = function (image, ...args) {
                                  return drawImage.call(this, image instanceof HTMLVideoElement ? scene : image, ...args);
                                };
                                Object.defineProperty(navigator, 'mediaDevices', {
                                  value: { getUserMedia: constraints => {
                                    if (constraints.video.facingMode.exact !== 'user' || constraints.audio) {
                                      throw new Error('Expected front camera only');
                                    }
                                    return Promise.resolve(stream);
                                  } }
                                });
                            """)
                            page.goto(f"http://127.0.0.1:{server.server_port}")
                            employee_id = page.locator("#employee-id")
                            employee_email = page.locator("#employee-email")
                            name = page.locator("#employee-name")
                            qr = page.locator("#pass-qr")
                            expect(name).to_be_hidden()
                            page.locator('[data-kind="employee"]').click()
                            expect(employee_email).to_have_attribute("type", "email")
                            expect(employee_id).to_be_disabled()
                            employee_email.fill("EMPLOYEE@example.com")
                            employee_email.press("Enter")
                            expect(name).to_be_focused()
                            page.locator("#edit-id").click()
                            expect(employee_email).to_be_focused()
                            page.locator('[data-kind="rider"]').click()
                            expect(employee_email).to_be_disabled()
                            expect(employee_id).to_have_attribute("inputmode", "numeric")
                            expect(employee_id).to_have_attribute("autocomplete", "off")
                            employee_id.fill("unknown")
                            employee_id.press("Enter")
                            expect(page.locator("#id-error")).to_be_visible()
                            expect(name).to_be_hidden()
                            employee_id.fill("1003")
                            employee_id.press("Enter")
                            expect(name).to_be_focused()
                            page.locator("#edit-id").click()
                            expect(employee_id).to_be_focused()
                            expect(employee_id).to_have_value("1003")
                            employee_id.fill("١٠٠١")
                            employee_id.press("Enter")
                            expect(name).to_be_focused()
                            expect(employee_id).to_be_hidden()
                            submit = page.locator('#ticket-form [type="submit"]')
                            expect(submit).to_be_disabled()
                            expect(page.locator('input[type="file"]')).to_have_count(0)
                            missing = page.request.post(f"http://127.0.0.1:{server.server_port}/api/ticket",
                                                        data={"id": "1001", "name": "أحمد علي"})
                            self.assertEqual(missing.status, 400)
                            page.locator("#selfie-open").click()
                            page.locator("#selfie-take").click()
                            expect(page.locator("#selfie-preview")).to_be_visible()
                            expect(submit).to_be_enabled()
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
