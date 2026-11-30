"use strict";

function openQRWorker() {
  const worker = new Worker("/static/qr-worker.js");
  let notify;
  let broken = false;

  function fail() {
    broken = true;
    notify?.({ error: true });
    worker.terminate();
  }

  worker.addEventListener("error", fail);
  worker.addEventListener("messageerror", fail);
  worker.addEventListener("message", ({ data }) => notify?.(data));

  function exchange(message, transfer = []) {
    if (broken) return Promise.reject(new Error("QR worker stopped"));
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(fail, 10000);
      notify = (reply) => {
        notify = undefined;
        clearTimeout(timeout);
        if (reply.error) reject(new Error("QR worker failed"));
        else resolve(reply);
      };
      try {
        worker.postMessage(message, transfer);
      } catch {
        fail();
      }
    });
  }

  const ready = exchange({});
  ready.catch(() => {});
  return async (context, width, height, thorough) => {
    await ready;
    const { data } = context.getImageData(0, 0, width, height);
    const reply = await exchange({ pixels: data.buffer, width, height, thorough }, [data.buffer]);
    return reply.code;
  };
}

async function prepareCameraDecoder() {
  let native;
  try {
    const formats = await window.BarcodeDetector?.getSupportedFormats();
    if (formats?.includes("qr_code")) {
      native = new window.BarcodeDetector({ formats: ["qr_code"] });
    }
  } catch {
    // The worker also handles browsers that expose an unavailable native detector.
  }
  let worker = native ? undefined : openQRWorker();

  return async (canvas, context, thorough) => {
    if (native) {
      try {
        const codes = await native.detect(canvas);
        return codes[0]?.rawValue;
      } catch {
        native = undefined;
      }
    }
    worker ??= openQRWorker();
    return worker(context, canvas.width, canvas.height, thorough);
  };
}

function createCameraReader(video, shouldRead, onCode, onError) {
  const canvas = document.createElement("canvas");
  const context = canvas.getContext("2d", { alpha: false, willReadFrequently: true });
  const decoder = prepareCameraDecoder().catch(() => null);
  let cameraRun = 0;
  let cancelFrame;
  let processing = false;

  function stop() {
    cameraRun += 1;
    cancelFrame?.();
    cancelFrame = undefined;
  }

  function start() {
    stop();
    const run = cameraRun;
    let frame = 0;
    let nextReadAt = 0;
    let lastVideoTime = -1;

    function queue() {
      if (run !== cameraRun) return;
      if (typeof video.requestVideoFrameCallback === "function") {
        const handle = video.requestVideoFrameCallback(read);
        cancelFrame = () => video.cancelVideoFrameCallback(handle);
      } else {
        const handle = requestAnimationFrame(read);
        cancelFrame = () => cancelAnimationFrame(handle);
      }
    }

    async function read(now, metadata) {
      if (run !== cameraRun) return;
      const videoTime = metadata?.mediaTime ?? video.currentTime;
      if (processing || !shouldRead() || video.readyState < 2 || now < nextReadAt || lastVideoTime === videoTime) {
        queue();
        return;
      }
      lastVideoTime = videoTime;
      nextReadAt = now + 42;

      const thorough = frame++ % 6 === 5;
      const width = video.videoWidth;
      const height = video.videoHeight;
      if (!width || !height) {
        queue();
        return;
      }
      const side = Math.round(Math.min(width, height) * .68);
      const sourceWidth = thorough ? width : side;
      const sourceHeight = thorough ? height : side;
      const scale = Math.min(1, (thorough ? 960 : 512) / Math.max(sourceWidth, sourceHeight));
      const outputWidth = Math.round(sourceWidth * scale);
      const outputHeight = Math.round(sourceHeight * scale);

      processing = true;
      try {
        const decode = await decoder;
        if (run !== cameraRun) return;
        if (!decode || !context) throw new Error("QR decoder unavailable");
        if (canvas.width !== outputWidth || canvas.height !== outputHeight) {
          canvas.width = outputWidth;
          canvas.height = outputHeight;
        }
        context.drawImage(video, (width - sourceWidth) / 2, (height - sourceHeight) / 2,
          sourceWidth, sourceHeight, 0, 0, outputWidth, outputHeight);
        const code = await decode(canvas, context, thorough);
        if (run === cameraRun) onCode(code, thorough);
        queue();
      } catch {
        if (run === cameraRun) onError();
      } finally {
        processing = false;
      }
    }

    queue();
  }

  return { start, stop };
}
