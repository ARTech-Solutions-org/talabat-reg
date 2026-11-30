"use strict";

const zxingPath = "/static/vendor/zxing-3.1.8/";
let reader;

function fallbackReader() {
  if (!self.jsQR) importScripts("/static/vendor/jsQR.js");
  return (pixels, width, height, thorough) => self.jsQR(pixels, width, height, {
    inversionAttempts: thorough ? "attemptBoth" : "dontInvert"
  })?.data;
}

async function prepareReader() {
  try {
    importScripts(zxingPath + "reader.js");
    await ZXingWASM.prepareZXingModule({
      overrides: { locateFile: (file) => zxingPath + file },
      fireImmediately: true
    });
    const rapidOptions = {
      formats: ["QRCode"], maxNumberOfSymbols: 1,
      tryHarder: false, tryDownscale: false, tryInvert: false
    };
    const thoroughOptions = { ...rapidOptions, tryHarder: true, tryInvert: true };
    return async (pixels, width, height, thorough) => {
      try {
        const results = await ZXingWASM.readBarcodesFromImageData(
          { data: pixels, width, height }, thorough ? thoroughOptions : rapidOptions
        );
        return results[0]?.text;
      } catch {
        const fallback = fallbackReader();
        reader = Promise.resolve(fallback);
        return fallback(pixels, width, height, thorough);
      }
    };
  } catch {
    return fallbackReader();
  }
}

self.addEventListener("message", async ({ data }) => {
  try {
    reader ??= prepareReader();
    const decode = await reader;
    if (data.pixels) {
      const { pixels, width, height, thorough } = data;
      const code = await decode(new Uint8ClampedArray(pixels), width, height, thorough);
      self.postMessage({ code });
    } else {
      self.postMessage({ ready: true });
    }
  } catch {
    self.postMessage({ error: true });
  }
});
