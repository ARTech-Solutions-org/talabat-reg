"use strict";

const selfie = (() => {
  const video = document.querySelector("#selfie-video");
  const preview = document.querySelector("#selfie-preview");
  const open = document.querySelector("#selfie-open");
  const take = document.querySelector("#selfie-take");
  const status = document.querySelector("#selfie-status");
  const form = video.closest("form");
  const submit = form.querySelector('[type="submit"]');
  let generation = 0;
  let photo = "";

  function report(message = "") {
    status.textContent = message;
    status.hidden = !message;
  }

  function stop() {
    generation += 1;
    video.srcObject?.getTracks().forEach(track => track.stop());
    video.srcObject = null;
    video.hidden = take.hidden = true;
    take.disabled = true;
    open.hidden = false;
    open.disabled = false;
  }

  function reset() {
    stop();
    photo = "";
    preview.hidden = true;
    preview.removeAttribute("src");
    open.textContent = "افتح الكاميرا الأمامية";
    submit.disabled = true;
    report();
  }

  open.addEventListener("click", async () => {
    if (open.disabled || submit.dataset.sending) return;
    reset();
    const attempt = generation;
    open.disabled = true;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: false, video: { facingMode: { exact: "user" }, width: { ideal: 960 }, height: { ideal: 960 } }
      });
      if (attempt !== generation) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      video.srcObject = stream;
      video.hidden = false;
      await video.play();
      if (attempt !== generation) return;
      open.hidden = true;
      take.hidden = false;
      take.disabled = false;
      stream.getVideoTracks()[0]?.addEventListener("ended", () => {
        if (attempt !== generation) return;
        stop();
        report("الكاميرا اتقفلت. افتحها تاني.");
      }, { once: true });
    } catch {
      if (attempt !== generation) return;
      stop();
      report("اسمح باستخدام الكاميرا الأمامية وافتحها تاني.");
    }
  });

  take.addEventListener("click", () => {
    if (video.readyState < 2 || !video.srcObject?.active) return;
    const side = Math.min(video.videoWidth, video.videoHeight);
    if (side < 160) {
      report("جودة الكاميرا منخفضة. جرّب كاميرا أمامية تانية.");
      return;
    }
    const frame = document.createElement("canvas");
    frame.width = frame.height = Math.min(side, 800);
    const context = frame.getContext("2d");
    context.translate(frame.width, 0);
    context.scale(-1, 1);
    context.drawImage(video, (video.videoWidth - side) / 2, (video.videoHeight - side) / 2,
                      side, side, 0, 0, frame.width, frame.height);
    photo = frame.toDataURL("image/jpeg", .84);
    preview.src = photo;
    preview.hidden = false;
    stop();
    open.textContent = "إعادة التصوير";
    submit.disabled = false;
    report();
  });

  window.addEventListener("pagehide", stop);
  document.addEventListener("visibilitychange", () => {
    if (document.hidden && video.srcObject) stop();
  });
  return { get photo() { return photo; }, reset };
})();
