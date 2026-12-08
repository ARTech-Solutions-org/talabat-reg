"""Exercise the camera loop and real check-in API with repeatable camera frames."""

import os
import base64
import io
import tempfile
import threading
import time
import unittest
from pathlib import Path

from flask import request
from PIL import Image
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import WSGIRequestHandler, make_server

from app import DEMO_KEY, ROOT, create_app


CAMERA_FIXTURE = """
// Some devices advertise QR support but return an empty result for valid codes.
window.BarcodeDetector = class {
  static async getSupportedFormats() { return ['qr_code']; }
  async detect() { return []; }
};
window.VideoFrame = undefined;
window.stuckMediaTime = false;
window.cameraDraws = 0;

window.screenLocks = [];
Object.defineProperty(navigator, 'wakeLock', { value: {
  request: async (type) => {
    const lock = { type, released: false, async release() { this.released = true; } };
    window.screenLocks.push(lock);
    return lock;
  }
}});
window.setTestVisibility = (hidden) => {
  Object.defineProperty(document, 'hidden', { configurable: true, value: hidden });
  document.dispatchEvent(new Event('visibilitychange'));
};

const source = document.createElement('canvas');
source.width = 1280;
source.height = 720;
const context = source.getContext('2d');
context.fillStyle = '#fff';
context.fillRect(0, 0, 1280, 720);

const track = { addEventListener() {}, stop() {} };
Object.defineProperty(navigator, 'mediaDevices', { value: {
  getUserMedia: async () => ({ getTracks: () => [track], getVideoTracks: () => [track] })
}});
Object.defineProperties(HTMLVideoElement.prototype, {
  srcObject: { set() {} },
  videoWidth: { get: () => 1280 },
  videoHeight: { get: () => 720 },
  readyState: { get: () => 4 },
  requestVideoFrameCallback: { configurable: true, value: callback => setTimeout(() => {
    const now = performance.now();
    callback(now, { mediaTime: window.stuckMediaTime ? 0 : now / 1000 });
  }, 33) },
  cancelVideoFrameCallback: { value: handle => clearTimeout(handle) },
  play: { value: async () => {} },
});

const drawImage = CanvasRenderingContext2D.prototype.drawImage;
CanvasRenderingContext2D.prototype.drawImage = function (image, ...dimensions) {
  if (image instanceof HTMLVideoElement) window.cameraDraws += 1;
  return drawImage.call(this, image instanceof HTMLVideoElement ? source : image, ...dimensions);
};

window.showTestTicket = async (url, left) => {
  const qr = new Image();
  qr.src = url;
  await qr.decode();
  context.fillRect(0, 0, 1280, 720);
  context.drawImage(qr, left, 220, 280, 280);
  window.ticketShownAt = performance.now();
};

document.addEventListener('DOMContentLoaded', () => {
  const result = document.querySelector('#scan-result');
  if (result) new MutationObserver(() => {
    if (!result.hidden) window.resultShownAt = performance.now();
  }).observe(result, { attributes: true, attributeFilter: ['hidden'] });
});
"""


class QuietRequests(WSGIRequestHandler):
    def log_request(self, *args):
        pass


class ScannerBrowserTest(unittest.TestCase):
    def check_browser(self, engine, *, slow_wasm=False, stuck_media_time=False, no_frame_callback=False):
        with tempfile.TemporaryDirectory() as temp, sync_playwright() as playwright:
            app = create_app(ROOT / "demo-roster.csv", Path(temp) / "demo.sqlite3",
                             DEMO_KEY, demo=True, secure_cookie=False)
            if slow_wasm:
                @app.before_request
                def delay_wasm():
                    if request.path.endswith(".wasm"):
                        time.sleep(3)

            client = app.test_client()
            with io.BytesIO() as output:
                Image.new("RGB", (320, 320), "orange").save(output, "JPEG")
                selfie = "data:image/jpeg;base64," + base64.b64encode(output.getvalue()).decode()
            tickets = [client.post("/api/ticket", json={"id": employee_id, "name": name, "selfie": selfie, "kind": kind}).json["qr"]
                       for employee_id, name, kind in [("1001", "أحمد علي", "rider"),
                                                       ("employee@example.com", "سارة محمود", "employee"),
                                                       ("1003", "نور", "rider")]]
            server = make_server("127.0.0.1", 0, app, threaded=True, request_handler=QuietRequests)
            thread = threading.Thread(target=server.serve_forever)
            thread.start()
            try:
                executable = os.getenv(f"PLAYWRIGHT_{engine.upper()}_EXECUTABLE")
                browser = getattr(playwright, engine).launch(executable_path=executable)
                phone = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
                phone.add_init_script(CAMERA_FIXTURE)
                page = phone.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                if not slow_wasm:
                    page.route("**/static/vendor/jsQR.js", lambda route: route.abort())

                base_url = f"http://127.0.0.1:{server.server_port}"
                registration = phone.request.get(base_url + "/")
                self.assertTrue(registration.ok)
                self.assertNotIn('href="/scan"', registration.text())
                page.goto(base_url + "/scan")
                expect(page.locator("#usher-login")).to_have_count(0)
                expect(page.locator("#camera-toggle")).to_be_disabled()
                self.assertEqual(phone.request.post(base_url + "/api/check-in", data={"token": ""}).status, 401)
                page.goto("about:blank")
                staff_link = base_url + "/scan#key=" + DEMO_KEY
                loaded = []
                page.on("response", lambda response: loaded.append(response.url) if response.ok else None)
                if slow_wasm:
                    page.goto(staff_link)
                else:
                    with page.expect_response(lambda res: res.url.endswith(".wasm")) as response:
                        page.goto(staff_link)
                    self.assertTrue(response.value.ok)
                expect(page.locator("#camera-toggle")).to_be_enabled()
                self.assertEqual(page.url, base_url + "/scan")
                expect(page.locator(".scan-tools button:visible")).to_have_count(1)
                expect(page.locator(".scan-card input")).to_have_count(0)
                expect(page.get_by_text("CAMERA / SCAN AREA", exact=True)).to_have_count(0)
                if stuck_media_time:
                    page.evaluate("window.stuckMediaTime = true")
                if no_frame_callback:
                    page.evaluate("Object.defineProperty(HTMLVideoElement.prototype, 'requestVideoFrameCallback', { value: undefined })")
                page.locator("#camera-toggle").click()
                expect(page.locator("#camera-stop")).to_be_visible()
                page.wait_for_function("screenLocks.length === 1 && screenLocks[0].type === 'screen'")
                if stuck_media_time or no_frame_callback:
                    page.wait_for_function("window.cameraDraws > 0")
                if not slow_wasm:
                    page.evaluate("window.setTestVisibility(true)")
                    page.wait_for_function("screenLocks[0].released")
                    page.evaluate("window.setTestVisibility(false)")
                    page.wait_for_function("screenLocks.length === 2 && !screenLocks[1].released")

                cases = [(tickets[0], 500, "RIDER", "")]
                if not slow_wasm:
                    cases.extend([(tickets[1], 72, "موظف", ""),
                                  (tickets[2], 500, "RIDER", "TOP PERFORMANCE")])
                for qr, left, role, subtitle in cases:
                    page.evaluate("([qr, left]) => window.showTestTicket(qr, left)", [qr, left])
                    expect(page.locator("#scan-result")).to_be_visible(timeout=5000)
                    expect(page.locator("#result-title")).to_have_text(role)
                    expect(page.locator("#result-subtitle")).to_have_text(subtitle)
                    latency = round(page.evaluate("window.resultShownAt - window.ticketShownAt"))
                    print(f"{engine} {'slow WASM' if slow_wasm else 'WASM'} x={left}: {latency} ms")
                    if slow_wasm:
                        self.assertTrue(any(url.endswith("/jsQR.js") for url in loaded))
                        self.assertFalse(any(url.endswith(".wasm") for url in loaded))
                        self.assertLess(latency, 2200)
                        page.wait_for_event("requestfinished", predicate=lambda sent: sent.url.endswith(".wasm"),
                                            timeout=5000)
                    page.locator("#result-close").click()
                    expect(page.locator("#scan-result")).to_be_hidden()
                page.locator("#camera-stop").click()
                expect(page.locator("#camera-toggle")).to_be_visible()
                expect(page.locator("#camera-video")).to_be_hidden()
                page.wait_for_function("screenLocks.every(lock => lock.released)")
                self.assertFalse(errors, errors)
                browser.close()
            finally:
                server.shutdown()
                thread.join()
                server.server_close()

    def test_chromium_wasm(self):
        self.check_browser("chromium")

    def test_webkit_wasm(self):
        self.check_browser("webkit")

    def test_webkit_slow_wasm_uses_jsqr(self):
        self.check_browser("webkit", slow_wasm=True)

    def test_webkit_stuck_media_time(self):
        self.check_browser("webkit", stuck_media_time=True)

    def test_webkit_animation_frame_with_static_time(self):
        self.check_browser("webkit", no_frame_callback=True)
