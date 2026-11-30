"use strict";

function createCameraReader(video, shouldRead, onCode, onError) {
  const buffers = [false, true].map(() => {
    const canvas = document.createElement("canvas");
    return { canvas, context: canvas.getContext("2d", { alpha: false, willReadFrequently: true }) };
  });
  let decoder = createQRDecoder();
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
    decoder ??= createQRDecoder();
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
      nextReadAt = now + 31;

      const thorough = frame++ % 4 === 3;
      const width = video.videoWidth;
      const height = video.videoHeight;
      if (!width || !height) {
        queue();
        return;
      }
      const side = Math.round(Math.min(width, height) * .68);
      const sourceWidth = thorough ? width : side;
      const sourceHeight = thorough ? height : side;
      const scale = Math.min(1, (thorough ? 960 : 480) / Math.max(sourceWidth, sourceHeight));
      const outputWidth = Math.round(sourceWidth * scale);
      const outputHeight = Math.round(sourceHeight * scale);
      const crop = [(width - sourceWidth) / 2, (height - sourceHeight) / 2,
        sourceWidth, sourceHeight, 0, 0, outputWidth, outputHeight];

      processing = true;
      try {
        const code = await decoder.read(video, crop, () => {
          const buffer = buffers[Number(thorough)];
          if (!buffer.context) throw new Error("Camera canvas unavailable");
          if (buffer.canvas.width !== outputWidth || buffer.canvas.height !== outputHeight) {
            buffer.canvas.width = outputWidth;
            buffer.canvas.height = outputHeight;
          }
          buffer.context.drawImage(video, ...crop);
          return buffer;
        }, thorough);
        if (run === cameraRun) onCode(code, thorough);
        queue();
      } catch {
        if (run === cameraRun) {
          decoder.close();
          decoder = undefined;
          onError();
        }
      } finally {
        processing = false;
      }
    }

    queue();
  }

  return { start, stop };
}
