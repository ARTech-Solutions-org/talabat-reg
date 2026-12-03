"use strict";

const storageKey = "talabat-event-ticket-v2";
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
let kind = "";

for (const button of idForm.querySelectorAll("[data-kind]")) {
  button.addEventListener("click", () => {
    if (idForm.querySelector('[type="submit"]').dataset.sending) return;
    kind = button.dataset.kind;
    const employee = kind === "employee";
    for (const option of idForm.querySelectorAll("[data-kind]")) {
      option.setAttribute("aria-pressed", String(option === button));
    }
    document.querySelector("#identifier-field").hidden = false;
    document.querySelector("#identifier-label").textContent = employee ? "الإيميل" : "الرقم التعريفي";
    document.querySelector("#confirmed-label").textContent = employee ? "الإيميل" : "الرقم التعريفي";
    editId.textContent = employee ? "تعديل الإيميل" : "تعديل الرقم";
    employeeId.type = employee ? "email" : "text";
    employeeId.autocomplete = employee ? "email" : "off";
    employeeId.maxLength = employee ? 254 : 64;
    employeeId.placeholder = employee ? "اكتب إيميلك" : "اكتب رقمك التعريفي";
    employeeId.value = "";
    employeeId.disabled = false;
    document.querySelector("#id-error").hidden = true;
    idForm.querySelector('[type="submit"]').hidden = false;
    employeeId.focus();
  });
}

async function switchStep(toName) {
  const outgoing = toName ? idForm : nameForm;
  const incoming = toName ? nameForm : idForm;
  const animate = Boolean(incoming.animate) && !matchMedia("(prefers-reduced-motion: reduce)").matches;
  const idBadge = document.querySelector("#confirmed-id");
  const pairs = [".hero-color", ".hero-logo", ".hero-dash"].map(selector => {
    const target = registerPanel.querySelector(selector);
    return { first: target.getBoundingClientRect(), target };
  });
  pairs.push({ first: outgoing.querySelector(".story-sticker").getBoundingClientRect(),
               target: incoming.querySelector(".story-sticker") });
  const idSource = toName ? employeeId : idBadge;
  const idTarget = toName ? idBadge : employeeId;
  const firstId = idSource.getBoundingClientRect();
  const firstIdColor = getComputedStyle(idSource).backgroundColor;
  const track = registerPanel.querySelector(".ride-track");
  const firstTrack = track.getBoundingClientRect();
  const oldBackground = getComputedStyle(document.querySelector(".attendee")).backgroundColor;
  registerPanel.dataset.switchingStarted = "";
  registerPanel.classList.toggle("is-morphing", animate);
  outgoing.inert = true;
  incoming.inert = true;
  outgoing.hidden = true;
  incoming.hidden = false;
  registerPanel.dataset.step = footer.dataset.step = toName ? "name" : "registration";
  registerPanel.setAttribute("aria-labelledby", toName ? "name-title" : "register-title");

  if (animate) {
    const timing = { duration: 760, easing: "cubic-bezier(.65,0,.16,1)" };
    // Run all layout reads before starting the morph, so each endpoint is measured at rest.
    const frames = pairs.map(({ first, target }) => {
      const last = target.getBoundingClientRect();
      const x = first.left - last.left + (first.width - last.width) / 2;
      const y = first.top - last.top + (first.height - last.height) / 2;
      const rest = getComputedStyle(target).transform;
      const inverse = `translate(${x}px,${y}px) scale(${first.width / last.width},${first.height / last.height})`;
      return { target, from: rest === "none" ? inverse : inverse + " " + rest, rest };
    });
    const lastTrack = track.getBoundingClientRect();
    const lastId = idTarget.getBoundingClientRect();
    const lastIdColor = getComputedStyle(idTarget).backgroundColor;
    const motions = frames.map(({ target, from, rest }) => target.animate(
      [{ transform: from }, { transform: rest }], timing
    ));
    motions.push(track.animate([
      { transform: `translate(${firstTrack.right - lastTrack.right}px,${firstTrack.bottom - lastTrack.bottom}px)` },
      { transform: "none" }
    ], timing));
    // Resize the field itself so its digits stay legible as it folds into the ID badge.
    motions.push(idTarget.animate([
      { width: firstId.width + "px", maxWidth: "none", backgroundColor: firstIdColor,
        transform: `translate(${firstId.right - lastId.right}px,${firstId.top - lastId.top}px)` },
      { width: lastId.width + "px", maxWidth: "none", backgroundColor: lastIdColor, transform: "none" }
    ], timing));
    const ink = getComputedStyle(registerPanel).getPropertyValue("--ink").trim();
    motions.push(registerPanel.animate([
      { backgroundColor: toName ? oldBackground : ink }, { backgroundColor: toName ? ink : oldBackground }
    ], timing));
    const reveal = toName ? incoming.querySelector(".name-card-body") : incoming.querySelector(".cta");
    motions.push(reveal.animate([
      { opacity: 0, transform: "translateY(20px)" }, { opacity: 1, transform: "none" }
    ], { duration: 400, delay: 300, fill: "backwards", easing: "ease-out" }));
    await Promise.allSettled(motions.map(motion => motion.finished));
    registerPanel.classList.remove("is-morphing");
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
  if (!checkingId && !selfie.photo) return;
  const field = checkingId ? employeeId : employeeName;
  const error = form.querySelector('[role="alert"]');
  const label = submit.firstElementChild;
  const readyLabel = label.textContent;
  error.hidden = true;
  submit.disabled = true;
  submit.dataset.sending = "true";
  field.readOnly = true;
  editId.disabled = true;
  label.textContent = checkingId ? "بنراجع الرقم…" : "بنجهّز تذكرتك…";
  try {
    const data = checkingId ? { id: employeeId.value.trim(), kind } : {
      id: verifiedId, name: employeeName.value.trim(), selfie: selfie.photo, kind
    };
    const response = await fetch(checkingId ? "/api/registration/check-id" : "/api/ticket", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data)
    });
    if (!checkingId && [400, 413].includes(response.status)) {
      error.textContent = "صوّر سيلفي تاني وجرّب.";
    } else if (!checkingId && response.status === 503) {
      error.textContent = "مقدرناش نحفظ السيلفي دلوقتي. جرّب تاني.";
    } else if (response.status === 422 || response.status === 400) {
      error.textContent = checkingId
        ? (kind === "employee" ? "الإيميل ده مش موجود في الكشف." : "الرقم ده مش موجود في الكشف. راجعه وجرّب تاني.")
        : "الاسم مش مطابق للكشف. اكتبه زي ما هو مسجّل.";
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
      selfie.reset();
      showTicket(ticket);
      return;
    }
  } catch {
    error.textContent = "في مشكلة في الاتصال. جرّب تاني.";
  } finally {
    delete submit.dataset.sending;
    submit.disabled = !checkingId && !selfie.photo;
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
  selfie.reset();
  nameForm.reset();
  nameForm.querySelector("#ticket-error").hidden = true;
  switchStep(false);
});
