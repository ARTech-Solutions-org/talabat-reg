"use strict";

function openQRWorker() {
  const worker = new Worker("/static/scanner/worker.js");
  let complete;
  let stopped = false;

  function close() {
    if (stopped) return;
    stopped = true;
    worker.terminate();
    complete?.({ error: true });
  }

  worker.addEventListener("error", close);
  worker.addEventListener("messageerror", close);
  worker.addEventListener("message", ({ data }) => complete?.(data));

  function exchange(message, transfer = []) {
    if (stopped) return Promise.reject(new Error("QR worker stopped"));
    return new Promise((resolve, reject) => {
      const timeout = setTimeout(close, 10000);
      complete = (reply) => {
        complete = undefined;
        clearTimeout(timeout);
        if (reply.error) reject(new Error("QR worker failed"));
        else resolve(reply);
      };
      try {
        worker.postMessage(message, transfer);
      } catch {
        complete({ error: true });
      }
    });
  }

  const ready = exchange({});
  ready.catch(() => {});
  let transferable = typeof VideoFrame === "function";

  async function read(video, crop, paint, thorough) {
    const { acceptsFrames } = await ready;
    if (transferable && acceptsFrames) {
      let frame;
      try {
        frame = new VideoFrame(video, { timestamp: Math.round(video.currentTime * 1e6) });
        const reply = await exchange({ frame, crop, thorough }, [frame]);
        if (!reply.unsupportedFrame) return reply.code;
      } catch (error) {
        if (stopped) throw error;
        // Some camera sources cannot be transferred even when VideoFrame exists.
      } finally {
        frame?.close();
      }
      transferable = false;
    }
    const { canvas, context } = paint();
    const { width, height } = canvas;
    const { data } = context.getImageData(0, 0, width, height);
    const reply = await exchange({ pixels: data.buffer, width, height, thorough }, [data.buffer]);
    return reply.code;
  }

  return { read, close };
}

function createQRDecoder() {
  let native;
  let worker;
  const initialize = (async () => {
    try {
      const formats = await window.BarcodeDetector?.getSupportedFormats();
      if (formats?.includes("qr_code")) native = new window.BarcodeDetector({ formats: ["qr_code"] });
    } catch {
      // A browser may expose the API without a working QR detector.
    }
    if (!native) worker = openQRWorker();
  })();
  initialize.catch(() => {});

  async function read(video, crop, paint, thorough) {
    await initialize;
    if (native) {
      try {
        const { canvas } = paint();
        const codes = await native.detect(canvas);
        return codes[0]?.rawValue;
      } catch {
        native = undefined;
      }
    }
    worker ??= openQRWorker();
    return worker.read(video, crop, paint, thorough);
  }

  return { read, close: () => worker?.close() };
}
