"use strict";

function playScreenMotion(screen, { wipe = true, burst = false } = {}) {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;

  screen.classList.remove("motion-enter");
  screen.querySelectorAll(":scope > .motion-wipe, :scope > .motion-burst").forEach((element) => element.remove());
  // Restart the entrance when a screen is reused after a scan or ticket reset.
  void screen.offsetWidth;
  screen.classList.add("motion-enter");

  if (burst) {
    const particles = document.createElement("div");
    particles.className = "motion-burst";
    particles.setAttribute("aria-hidden", "true");
    for (let index = 0; index < 16; index += 1) particles.append(document.createElement("i"));
    screen.prepend(particles);
    setTimeout(() => particles.remove(), 1000);
  }

  if (wipe) {
    const overlay = document.createElement("div");
    overlay.className = "motion-wipe";
    overlay.setAttribute("aria-hidden", "true");
    screen.append(overlay);
    overlay.addEventListener("animationend", () => overlay.remove(), { once: true });
  }
}
