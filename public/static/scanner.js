"use strict";

function post(path, body = {}) {
  return fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body)
  });
}

const login = document.querySelector("#usher-login");

if (login) {
  const feedback = document.querySelector("#login-error");
  const button = login.querySelector("button");
  login.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (button.disabled) return;
    feedback.hidden = true;
    button.disabled = true;
    try {
      const response = await post("/api/usher/login", { key: login.elements.key.value });
      if (response.ok) {
        window.location.replace("/scan");
        return;
      }
      if (response.status === 429) feedback.textContent = "محاولات كتير. استنى دقيقة وجرّب تاني.";
      else if (response.status === 401) feedback.textContent = "الكود غير صحيح.";
      else throw new Error("Login unavailable");
    } catch {
      feedback.textContent = "في مشكلة في الاتصال. جرّب تاني.";
    }
    button.disabled = false;
    feedback.hidden = false;
  });
} else {
  const form = document.querySelector("#scan-form");
  const field = document.querySelector("#scan-input");
  const scanButton = form.querySelector("button");
  const card = document.querySelector(".scan-card");
  const header = document.querySelector(".site-header");
  const result = document.querySelector("#scan-result");
  const video = document.querySelector("#camera-video");
  const startButton = document.querySelector("#camera-toggle");
  const stopButton = document.querySelector("#camera-stop");
  const cameraStatus = document.querySelector("#camera-status");
  const leave = document.querySelector("#usher-logout");
  let stream;
  let cameraRequest = 0;
  let previousToken;
  let emptySince;
  let scanning = false;
  let resultTimer;
  const camera = createCameraReader(video, () => !scanning && result.hidden && !document.hidden,
    observeCode, () => {
      stopCamera();
      cameraStatus.textContent = "قارئ الكاميرا مش متاح. جرّب تفتح الصفحة تاني أو استخدم السكانر الخارجي.";
    });

  function focusInput() {
    if (matchMedia("(pointer: fine)").matches) field.focus({ preventScroll: true });
  }

  function dismissResult() {
    clearTimeout(resultTimer);
    result.hidden = true;
    card.inert = false;
    header.inert = false;
    emptySince = undefined;
    focusInput();
  }

  function showResult(tone, icon, status, title, name = "") {
    result.dataset.tone = tone;
    document.querySelector("#result-icon").textContent = icon;
    document.querySelector("#result-status").textContent = status;
    document.querySelector("#result-title").textContent = title;
    document.querySelector("#result-name").textContent = name;
    card.inert = true;
    header.inert = true;
    result.hidden = false;
    result.focus();
    resultTimer = setTimeout(dismissResult, 4000);
  }

  async function checkIn(token) {
    if (!token || scanning || !result.hidden) return;
    scanning = true;
    scanButton.disabled = true;
    field.value = "";
    try {
      const response = await post("/api/check-in", { token });
      if (response.status === 401) {
        window.location.replace("/scan");
        return;
      }
      const pass = await response.json();
      if (response.ok && pass.status === "accepted") {
        showResult(pass.color, "✓", "تم تسجيل الدخول", pass.role, pass.name);
      } else if (response.status === 409 && pass.status === "used") {
        showResult("warning", "!", "تذكرة مستخدمة", "الدخول اتسجّل قبل كده");
      } else if (response.status === 404 && pass.status === "invalid") {
        showResult("warning", "×", "تذكرة غير صالحة", "الكود غير معروف");
      } else {
        throw new Error("Check-in unavailable");
      }
    } catch {
      previousToken = undefined;
      showResult("warning", "!", "مشكلة في الاتصال", "جرّب الاسكان تاني");
    } finally {
      scanning = false;
      scanButton.disabled = false;
    }
  }

  function observeCode(value, fullFrame) {
    if (scanning || !result.hidden) return;
    const token = value?.trim();
    if (token) {
      emptySince = undefined;
      if (token !== previousToken) {
        previousToken = token;
        checkIn(token);
      }
    } else if (fullFrame) {
      const now = performance.now();
      emptySince ??= now;
      if (now - emptySince > 450) previousToken = undefined;
    }
  }

  function stopCamera({ restoreFocus = true } = {}) {
    cameraRequest += 1;
    camera.stop();
    stream?.getTracks().forEach((track) => track.stop());
    stream = undefined;
    video.srcObject = null;
    video.hidden = true;
    startButton.hidden = false;
    stopButton.hidden = true;
    cameraStatus.textContent = "";
    previousToken = undefined;
    emptySince = undefined;
    if (restoreFocus) focusInput();
  }

  startButton.addEventListener("click", async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      cameraStatus.textContent = "الكاميرا مش متاحة هنا. استخدم السكانر الخارجي أو افتح الصفحة عبر HTTPS.";
      return;
    }
    startButton.disabled = true;
    cameraStatus.textContent = "";
    const requestId = ++cameraRequest;
    try {
      const selected = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: "environment" }, width: { ideal: 1280 },
          height: { ideal: 720 }, frameRate: { ideal: 30 }
        },
        audio: false
      });
      if (requestId !== cameraRequest) {
        selected.getTracks().forEach((track) => track.stop());
        return;
      }
      stream = selected;
      video.srcObject = stream;
      await video.play();
      if (requestId !== cameraRequest) return;
      const track = stream.getVideoTracks()[0];
      track?.addEventListener("ended", () => {
        if (requestId !== cameraRequest) return;
        stopCamera();
        cameraStatus.textContent = "الكاميرا اتقفلت. شغّلها تاني أو استخدم السكانر الخارجي.";
      }, { once: true });
      if (track?.getCapabilities?.().focusMode?.includes("continuous")) {
        track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }).catch(() => {});
      }
      video.hidden = false;
      startButton.hidden = true;
      stopButton.hidden = false;
      camera.start();
      focusInput();
    } catch {
      if (requestId === cameraRequest) {
        stopCamera();
        cameraStatus.textContent = "مقدرناش نشغّل الكاميرا. اتأكد من إذن الكاميرا أو استخدم السكانر الخارجي.";
      }
    } finally {
      startButton.disabled = false;
    }
  });

  stopButton.addEventListener("click", () => stopCamera());
  window.addEventListener("pagehide", () => stopCamera({ restoreFocus: false }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    checkIn(field.value.trim());
  });
  document.querySelector("#result-close").addEventListener("click", dismissResult);
  result.addEventListener("keydown", (event) => {
    if (event.key === "Escape") dismissResult();
  });

  leave.addEventListener("click", async () => {
    leave.disabled = true;
    try {
      const response = await post("/api/usher/logout");
      if (!response.ok) throw new Error("Logout unavailable");
      window.location.replace("/scan");
    } catch {
      cameraStatus.textContent = "تسجيل الخروج متاح لما الاتصال يرجع. جرّب تاني.";
      leave.disabled = false;
    }
  });

  focusInput();
}
