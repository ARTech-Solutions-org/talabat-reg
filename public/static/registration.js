"use strict";

const storageKey = "talabat-event-ticket-v1";
const idForm = document.querySelector("#id-form");
const nameForm = document.querySelector("#ticket-form");
const employeeId = document.querySelector("#employee-id");
const employeeName = document.querySelector("#employee-name");
const editId = document.querySelector("#edit-id");
const registerPanel = document.querySelector("#register-panel");
const passPanel = document.querySelector("#pass-panel");
const passQR = document.querySelector("#pass-qr");
const passId = document.querySelector("#pass-id");
const footer = document.querySelector("#attendee-foot");
let verifiedId = "";

async function switchStep(toName) {
  const outgoing = toName ? idForm : nameForm;
  const incoming = toName ? nameForm : idForm;
  const direction = toName ? 1 : -1;
  registerPanel.dataset.switchingStarted = "";
  outgoing.inert = true;
  incoming.inert = true;
  incoming.hidden = false;
  footer.dataset.step = toName ? "name" : "registration";
  registerPanel.setAttribute("aria-labelledby", toName ? "name-title" : "register-title");

  if (incoming.animate && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    const outgoingMotion = outgoing.animate([
      { opacity: 1, transform: "translateX(0)" },
      { opacity: 0, transform: `translateX(${direction * 38}px)` }
    ], { duration: 180, easing: "ease-in", fill: "forwards" });
    const incomingMotion = incoming.animate([
      { opacity: 0, transform: `translateX(${direction * -42}px)` },
      { opacity: 1, transform: "translateX(0)" }
    ], { duration: 330, delay: 95, easing: "cubic-bezier(.2,.8,.2,1)", fill: "backwards" });
    await Promise.allSettled([outgoingMotion.finished, incomingMotion.finished]);
    outgoing.hidden = true;
    outgoingMotion.cancel();
  } else {
    outgoing.hidden = true;
  }
  incoming.inert = false;
  (toName ? employeeName : employeeId).focus();
}

function showTicket(ticket, moveFocus = true) {
  passQR.src = ticket.qr;
  document.querySelector("#pass-name").textContent = ticket.name;
  passId.textContent = ticket.id ? `ID · ${ticket.id}` : "";
  passId.hidden = !ticket.id;
  document.querySelector("#pass-intro").textContent = moveFocus ? "نشوفك في الإيفنت يا بطل!" : "احتفظنا بكارتك على الجهاز ده.";
  document.querySelector("#pass-download").href = ticket.qr;
  registerPanel.hidden = true;
  passPanel.hidden = false;
  footer.dataset.step = "ticket";
  playScreenMotion(passPanel, { burst: true });
  if (moveFocus) {
    passPanel.focus({ preventScroll: true });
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

async function submitStep(event) {
  event.preventDefault();
  const form = event.currentTarget;
  const checkingId = form === idForm;
  const submit = form.querySelector('[type="submit"]');
  if (submit.disabled || form.hidden || form.inert) return;
  const field = checkingId ? employeeId : employeeName;
  const error = form.querySelector(".form-error");
  const label = submit.firstElementChild;
  const readyLabel = label.textContent;
  error.hidden = true;
  submit.disabled = true;
  field.readOnly = true;
  editId.disabled = true;
  label.textContent = checkingId ? "بنراجع الرقم…" : "بنجهّز تذكرتك…";
  try {
    const data = checkingId ? { id: employeeId.value.trim() } : { id: verifiedId, name: employeeName.value.trim() };
    const response = await fetch(checkingId ? "/api/registration/check-id" : "/api/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data)
    });
    if (response.status === 422 || response.status === 400) {
      error.textContent = checkingId ? "الرقم ده مش موجود في الكشف. راجعه وجرّب تاني." : "الاسم مش مطابق للكشف. اكتبه زي ما هو مسجّل.";
    } else if (response.status === 429) {
      error.textContent = "محاولات كتير. استنى دقيقة وجرّب تاني.";
    } else {
      if (!response.ok) throw new Error("Ticket unavailable");
      const result = await response.json();
      if (checkingId) {
        if (result.ok !== true) throw new Error("Invalid ID response");
        verifiedId = data.id;
        document.querySelector("#confirmed-id").textContent = verifiedId;
        await switchStep(true);
        return;
      }
      const ticket = result;
      if (!isTicket(ticket)) throw new Error("Invalid ticket");
      try {
        localStorage.setItem(storageKey, JSON.stringify(ticket));
      } catch {
        // Keep the download available even when storage fails.
      }
      idForm.reset();
      nameForm.reset();
      showTicket(ticket);
      return;
    }
  } catch {
    error.textContent = "في مشكلة في الاتصال. جرّب تاني.";
  } finally {
    submit.disabled = false;
    field.readOnly = false;
    editId.disabled = false;
    label.textContent = readyLabel;
  }
  error.hidden = false;
}

idForm.addEventListener("submit", submitStep);
nameForm.addEventListener("submit", submitStep);
editId.addEventListener("click", () => {
  verifiedId = "";
  nameForm.reset();
  nameForm.querySelector(".form-error").hidden = true;
  switchStep(false);
});
