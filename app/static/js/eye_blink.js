(function () {
  'use strict';

  const video = document.getElementById('camera-video');
  const cameraStatus = document.getElementById('camera-status');
  const toggle = document.getElementById('eye-blink-toggle');
  const status = document.getElementById('eye-blink-status');
  const count = document.getElementById('eye-blink-count');
  if (!video || !cameraStatus || !toggle || !status || !count) return;

  const FRAME_INTERVAL_MS = 50;
  const MODEL_PATH = '/static/models/face_landmarker.task';
  const WASM_BASE_PATH = '/static/vendor/mediapipe/wasm';

  let worker = null;
  let workerReady = false;
  let workerBusy = false;
  let running = false;
  let generation = 0;
  let lastFrameAt = 0;
  let lastTimestampMs = 0;
  let lastVideoTime = -1;
  let animationFrameId = 0;
  let videoFrameCallbackId = 0;
  let lastStatus = '';

  function setStatus(message) {
    if (lastStatus === message) return;
    lastStatus = message;
    status.textContent = message;
  }

  function setCount(value) {
    count.textContent = String(value);
  }

  function cameraIsOn() {
    return cameraStatus.getAttribute('data-state') === 'on';
  }

  function stopDetection(message) {
    running = false;
    workerBusy = false;
    workerReady = false;
    generation += 1;
    if (animationFrameId) cancelAnimationFrame(animationFrameId);
    if (videoFrameCallbackId && video.cancelVideoFrameCallback) {
      video.cancelVideoFrameCallback(videoFrameCallbackId);
    }
    animationFrameId = 0;
    videoFrameCallbackId = 0;
    if (worker) {
      worker.terminate();
      worker = null;
    }
    setCount(0);
    setStatus(message);
  }

  function handleWorkerError(message) {
    console.error('Eye-blink detection worker failed:', message);
    stopDetection(
      'Local blink detection is unavailable. Check that the bundled model assets are present, then reload.',
    );
    toggle.checked = false;
  }

  function processFrame(timestamp) {
    if (
      !running ||
      !workerReady ||
      workerBusy ||
      video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA ||
      video.currentTime === lastVideoTime ||
      timestamp - lastFrameAt < FRAME_INTERVAL_MS
    ) {
      return;
    }

    lastVideoTime = video.currentTime;
    lastFrameAt = timestamp;
    lastTimestampMs = Math.max(Math.round(timestamp), lastTimestampMs + 1);
    workerBusy = true;

    createImageBitmap(video)
      .then((bitmap) => {
        if (!running || !worker) {
          bitmap.close();
          workerBusy = false;
          return;
        }
        worker.postMessage(
          { type: 'frame', generation, timestampMs: lastTimestampMs, bitmap },
          [bitmap],
        );
      })
      .catch((error) => {
        handleWorkerError(error instanceof Error ? error.message : 'Camera frame transfer failed.');
      });
  }

  function scheduleFrame() {
    if (!running) return;
    if (typeof video.requestVideoFrameCallback === 'function') {
      videoFrameCallbackId = video.requestVideoFrameCallback((timestamp) => {
        processFrame(timestamp);
        scheduleFrame();
      });
    } else {
      animationFrameId = requestAnimationFrame((timestamp) => {
        processFrame(timestamp);
        scheduleFrame();
      });
    }
  }

  function startFrameLoop() {
    if (running || !workerReady) return;
    running = true;
    lastFrameAt = 0;
    lastVideoTime = -1;
    setStatus('Blink detection is active on this device. Blink counts are not sent or saved.');
    scheduleFrame();
  }

  function startDetection() {
    if (!toggle.checked) {
      stopDetection('Blink detection is off.');
      return;
    }
    if (!cameraIsOn()) {
      setStatus('Enabled. Start the camera to detect blinks locally.');
      return;
    }
    if (document.hidden) {
      setStatus('Enabled. Blink detection starts when this page is visible.');
      return;
    }
    if (worker) return;

    generation += 1;
    const activeGeneration = generation;
    setCount(0);
    setStatus('Loading the local face-landmark model…');

    try {
      worker = new Worker('/static/js/eye_blink_worker.js', { type: 'module' });
      worker.addEventListener('message', (event) => {
        const message = event.data;
        if (!message || message.generation !== activeGeneration) return;
        if (message.type === 'ready') {
          workerReady = true;
          startFrameLoop();
        } else if (message.type === 'result') {
          workerBusy = false;
          setCount(message.blinkCount);
          const faceCount = message.facesCount;
          const blinkCount = message.blinkCount;
          setStatus(
            faceCount > 0
              ? `Detecting locally. ${faceCount} face${faceCount === 1 ? '' : 's'} in view; ${blinkCount} blink${blinkCount === 1 ? '' : 's'} this camera session.`
              : 'No face in view. Blink detection remains on this device.',
          );
        } else if (message.type === 'error') {
          handleWorkerError(message.message || 'Blink analysis failed.');
        }
      });
      worker.addEventListener('error', (event) => {
        handleWorkerError(event.message || 'The local model worker could not start.');
      });
      worker.postMessage({
        type: 'initialize',
        generation: activeGeneration,
        modelPath: MODEL_PATH,
        wasmBasePath: WASM_BASE_PATH,
      });
    } catch (error) {
      handleWorkerError(
        error instanceof Error ? error.message : 'The local model worker could not start.',
      );
    }
  }

  toggle.addEventListener('change', () => {
    if (toggle.checked) {
      startDetection();
    } else {
      stopDetection('Blink detection is off.');
    }
  });

  new MutationObserver(() => {
    if (!cameraIsOn()) {
      stopDetection('Camera is off. Blink detection has stopped.');
    } else if (toggle.checked) {
      startDetection();
    }
  }).observe(cameraStatus, { attributes: true, attributeFilter: ['data-state'] });

  document.addEventListener('visibilitychange', () => {
    if (document.hidden && worker) {
      stopDetection('Paused while this page is hidden.');
    } else if (toggle.checked && cameraIsOn()) {
      startDetection();
    }
  });

  window.addEventListener('pagehide', () => {
    stopDetection('Blink detection stopped.');
  });
  setStatus('Off. Enable blink detection to analyze the live camera locally.');
})();
