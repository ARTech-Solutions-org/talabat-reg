"use strict";

const zxingPath = "/static/vendor/zxing-3.1.8/";
const acceptsFrames = typeof VideoFrame === "function" && typeof OffscreenCanvas === "function";
const frameBuffers = [undefined, undefined];
let wasmReader;
let wasmFailed = false;
let fallback;

function fallbackReader() {
  if (!self.jsQR) importScripts("/static/vendor/jsQR.js");
  return (pixels, width, height, thorough) => self.jsQR(pixels, width, height, {
    inversionAttempts: thorough ? "attemptBoth" : "dontInvert"
  })?.data;
}

async function prepareWasm() {
  importScripts(zxingPath + "reader.js");
  await ZXingWASM.prepareZXingModule({
    overrides: { locateFile: (file) => zxingPath + file },
    fireImmediately: true
  });
  const rapid = {
    formats: ["QRCode"], maxNumberOfSymbols: 1,
    tryHarder: false, tryDownscale: false, tryInvert: false
  };
  const careful = { ...rapid, tryHarder: true, tryInvert: true };
  return async (pixels, width, height, thorough) => {
    const results = await ZXingWASM.readBarcodesFromImageData(
      { data: pixels, width, height }, thorough ? careful : rapid
    );
    return results[0]?.text;
  };
}

const wasmReady = prepareWasm().then((decode) => {
  wasmReader = decode;
  return decode;
}, () => null);
let warmupTimer;
// Keep the first scan responsive on slow Wi-Fi while WebAssembly warms up.
const earlyWasm = Promise.race([
  wasmReady,
  new Promise((resolve) => { warmupTimer = setTimeout(resolve, 250); })
]).finally(() => clearTimeout(warmupTimer));

async function readQR(pixels, width, height, thorough) {
  const wasm = !wasmFailed && (wasmReader ?? await earlyWasm);
  if (wasm) {
    try {
      return await wasm(pixels, width, height, thorough);
    } catch {
      wasmFailed = true;
    }
  }

  try {
    fallback ??= fallbackReader();
  } catch (error) {
    // A failed fallback download should not interrupt an available WASM reader.
    const lateWasm = !wasmFailed && await wasmReady;
    if (lateWasm) return lateWasm(pixels, width, height, thorough);
    throw error;
  }
  return fallback(pixels, width, height, thorough);
}

self.addEventListener("message", async ({ data }) => {
  try {
    if (data.frame) {
      const { frame, crop, thorough } = data;
      const [width, height] = crop.slice(6);
      let pixels;
      try {
        const bufferIndex = Number(thorough);
        const context = frameBuffers[bufferIndex] ??= new OffscreenCanvas(width, height)
          .getContext("2d", { alpha: false, willReadFrequently: true });
        if (context.canvas.width !== width || context.canvas.height !== height) {
          context.canvas.width = width;
          context.canvas.height = height;
        }
        context.drawImage(frame, ...crop);
        pixels = context.getImageData(0, 0, width, height).data;
      } catch {
        self.postMessage({ unsupportedFrame: true });
        return;
      } finally {
        frame.close();
      }
      self.postMessage({ code: await readQR(pixels, width, height, thorough) });
    } else if (data.pixels) {
      const { pixels, width, height, thorough } = data;
      const code = await readQR(new Uint8ClampedArray(pixels), width, height, thorough);
      self.postMessage({ code });
    } else {
      self.postMessage({ acceptsFrames });
    }
  } catch {
    self.postMessage({ error: true });
  }
});
