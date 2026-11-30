"use strict";

const storageKey = "talabat-event-ticket-v1";
const form = document.querySelector("#ticket-form");
const registerPanel = document.querySelector("#register-panel");
const passPanel = document.querySelector("#pass-panel");
const passQR = document.querySelector("#pass-qr");
const passId = document.querySelector("#pass-id");
const passTitle = document.querySelector("#pass-title");
const footer = document.querySelector("#attendee-foot");
const error = document.querySelector("#ticket-error");
const submit = form.querySelector("button");
const submitLabel = submit.querySelector("span");

function showTicket(ticket, moveFocus = true) {
  passQR.src = ticket.qr;
  document.querySelector("#pass-name").textContent = ticket.name;
  passId.textContent = ticket.id ? `ID · ${ticket.id}` : "";
  passId.hidden = !ticket.id;
  passTitle.textContent = moveFocus ? "كارتك جاهز!" : "كارتك مستنيك!";
  document.querySelector("#pass-intro").textContent = moveFocus ? "نشوفك في الإيفنت يا بطل!" : "احتفظنا بكارتك على الجهاز ده.";
  document.querySelector("#pass-download").href = ticket.qr;
  registerPanel.hidden = true;
  passPanel.hidden = false;
  footer.dataset.step = "ticket";
  playScreenMotion(passPanel, { burst: true });
  if (moveFocus) {
    passTitle.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function isTicket(ticket) {
  return typeof ticket?.name === "string" && typeof ticket.qr === "string" &&
    /^data:image\/png;base64,[A-Za-z0-9+/]+=*$/.test(ticket.qr);
}

try {
  const cached = JSON.parse(localStorage.getItem(storageKey));
  if (isTicket(cached)) showTicket(cached, false);
} catch {
  // Registration also works when the browser blocks storage.
}
if (!registerPanel.hidden) playScreenMotion(registerPanel);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (submit.disabled) return;
  error.hidden = true;
  submit.disabled = true;
  submitLabel.textContent = "بنجهّز تذكرتك…";
  try {
    const response = await fetch("/api/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.fromEntries(new FormData(form)))
    });
    if (response.status === 422 || response.status === 400) {
      error.textContent = "البيانات مش مطابقة. اتأكد من اسمك ورقمك المسجّلين.";
    } else if (response.status === 429) {
      error.textContent = "محاولات كتير. استنى دقيقة وجرّب تاني.";
    } else {
      if (!response.ok) throw new Error("Ticket unavailable");
      const ticket = await response.json();
      if (!isTicket(ticket)) throw new Error("Invalid ticket");
      try {
        localStorage.setItem(storageKey, JSON.stringify(ticket));
      } catch {
        // Keep the download available even when storage fails.
      }
      form.reset();
      showTicket(ticket);
      return;
    }
  } catch {
    error.textContent = "في مشكلة في الاتصال. جرّب تاني.";
  } finally {
    submit.disabled = false;
    submitLabel.textContent = "استلم كارت الدخول";
  }
  error.hidden = false;
});

document.querySelector("#forget-pass").addEventListener("click", () => {
  try {
    localStorage.removeItem(storageKey);
  } catch {
    // The current ticket can still be cleared from the page.
  }
  passQR.removeAttribute("src");
  document.querySelector("#pass-name").textContent = "";
  passId.textContent = "";
  document.querySelector("#pass-download").removeAttribute("href");
  passPanel.hidden = true;
  registerPanel.hidden = false;
  footer.dataset.step = "registration";
  playScreenMotion(registerPanel);
  form.querySelector("input").focus();
});
