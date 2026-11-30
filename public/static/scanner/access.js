"use strict";

async function activateStaffLink() {
  const key = new URLSearchParams(location.hash.slice(1)).get("key");
  if (!key) return;
  history.replaceState(null, "", location.pathname + location.search);
  const start = document.querySelector("#camera-toggle");
  if (!start.disabled) return;

  const status = document.querySelector("#camera-status");
  status.textContent = "بنفعّل لينك الاسكان…";
  try {
    const response = await post("/api/usher/login", { key });
    if (response.ok) {
      start.disabled = false;
      document.querySelector(".scan-foot").hidden = false;
      status.textContent = "";
    } else if (response.status === 401) {
      status.textContent = "لينك الاسكان غير صالح. اطلب اللينك من مسؤول الدخول.";
    } else if (response.status === 429) {
      status.textContent = "محاولات كتير. استنى دقيقة وافتح لينك الفريق تاني.";
    } else {
      throw new Error("Scanner unavailable");
    }
  } catch {
    status.textContent = "تعذّر تفعيل الاسكان. افتح لينك الفريق تاني لما الاتصال يرجع.";
  }
}

activateStaffLink();
window.addEventListener("hashchange", activateStaffLink);
