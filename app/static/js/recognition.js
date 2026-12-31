/**
 * recognition.js - Frontend client for live face detection, person recognition,
 * facial expression classification, and accessible voice feedback (Phase 5).
 * Strictly adheres to CSP: self-hosted, no inline handlers, full keyboard & screen-reader support.
 */
(function () {
  'use strict';

  // Camera & canvas elements
  const video = document.getElementById('camera-video');
  const overlay = document.getElementById('camera-overlay');
  const cameraStatus = document.getElementById('camera-status');
  const recognizeBtn = document.getElementById('recognize-btn');
  const liveToggle = document.getElementById('live-recognition-toggle');
  const uploadInput = document.getElementById('upload-image-input');
  const snapshotBtn = document.getElementById('snapshot-btn');
  const autoSnapshotToggle = document.getElementById('auto-snapshot-toggle');
  let lastAutoSnapshotTime = 0;

  // Recognition Results panel elements
  const resultPerson = document.getElementById('result-person');
  const resultSimilarity = document.getElementById('result-similarity');
  const resultFacesCount = document.getElementById('result-faces-count');
  const resultLatency = document.getElementById('result-latency');
  const resultExpression = document.getElementById('result-expression');
  const announcement = document.getElementById('recognition-announcement');
  const telemetryKnownCount = document.getElementById('telemetry-known-count');
  const telemetryUnknownCount = document.getElementById('telemetry-unknown-count');
  const confidenceDialRing = document.getElementById('confidence-dial-ring');
  const confidenceDialText = document.getElementById('confidence-dial-text');
  const confidenceZoneBadge = document.getElementById('confidence-zone-badge');

  // Phase 6 Status & Breakdown elements
  const recognitionModeBadge = document.getElementById('recognition-mode-badge');
  const processingIndicator = document.getElementById('processing-indicator');
  const facesDetailContainer = document.getElementById('faces-detail-container');
  const facesDetailList = document.getElementById('faces-detail-list');

  // Redesign HUD Elements: Audio Waveform & Emotion Distribution
  const audioWaveform = document.getElementById('audio-waveform');
  const emotionBarsContainer = document.getElementById('emotion-bars-container');
  const emotionBarsList = document.getElementById('emotion-bars-list');

  // Voice Feedback elements (Phase 5)
  const speechStatusBadge = document.getElementById('speech-status-badge');
  const latestAnnouncementText = document.getElementById('latest-announcement-text');
  const muteBtn = document.getElementById('mute-speech-btn');
  const muteBtnText = document.getElementById('mute-btn-text');
  const repeatBtn = document.getElementById('repeat-speech-btn');
  const speechRateSelect = document.getElementById('speech-rate-select');
  const speechCooldownSelect = document.getElementById('speech-cooldown-select');
  const audioModeSelect = document.getElementById('audio-mode-select');

  if (!recognizeBtn || !overlay) {
    return;
  }

  function escapeHtml(str) {
    if (str == null) return '';
    return String(str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  // State variables
  let isProcessing = false;
  let activeRequestId = 0;
  // One random id per continuous-recognition session: the server confirms a name only
  // after several agreeing frames of the same stream (#92).
  let liveStreamId = null;
  let liveProofStreamId = null;
  let liveProofExpiresAt = 0;
  let livenessRetryAt = 0;
  // The server starts a proof's clock before its answer arrives, so renew the proof a little early.
  const PROOF_EXPIRY_MARGIN_MS = 1000;
  // 10 frames at this pace cover about 6 s, long enough to hear the spoken direction and follow it.
  // The server checks every frame, so more frames make a slow server slower.
  const LIVENESS_FRAME_COUNT = 10;
  const LIVENESS_FRAME_INTERVAL_MS = 640;

  function newStreamId() {
    const bytes = crypto.getRandomValues(new Uint8Array(16));
    return Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  }

  // Use the confirmed identity, never a single frame's guess (#92). A frame that matched
  // someone whose name is not confirmed yet is shown as "Checking…" and never spoken.
  function applyConfirmation(face) {
    const c = face.confirmation;
    if (!c) {
      if (face.status === 'recognized') {
        return Object.assign({}, face, { status: 'uncertain', confirming: true, person_id: null, name: 'Checking…' });
      }
      return face;
    }
    if (c.state === 'confirmed') {
      return Object.assign({}, face, { status: 'recognized', person_id: c.person_id, name: c.name });
    }
    if (face.status === 'recognized' || c.state === 'pending') {
      return Object.assign({}, face, { status: 'uncertain', confirming: true, person_id: null, name: 'Checking…' });
    }
    return face;
  }
  let activeAbortController = null;
  let liveInterval = null;
  let isSpeechMuted = false;
  let lastSpokenMessage = '';
  let lastSpokenTime = 0;
  let previousPeopleInScene = [];
  let audioMode = 'webspeech';
  try {
    audioMode = localStorage.getItem('ai_person_audio_mode') || 'webspeech';
  } catch (e) {}
  const hasSupportedSpeech = 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance !== 'undefined';

  function syncAudioMode() {
    if (audioMode === 'aria') {
      if (hasSupportedSpeech) {
        try { window.speechSynthesis.cancel(); } catch (e) {}
      }
      if (announcement) {
        announcement.setAttribute('aria-live', 'polite');
      }
      if (speechStatusBadge) {
        speechStatusBadge.className = 'badge badge--primary';
        speechStatusBadge.textContent = 'Screen reader announcements';
      }
      if (audioWaveform) {
        audioWaveform.classList.remove('is-speaking');
      }
    } else {
      if (announcement) {
        announcement.setAttribute('aria-live', 'off');
      }
      if (speechStatusBadge) {
        speechStatusBadge.className = isSpeechMuted ? 'badge badge--warning' : 'badge badge--success';
        speechStatusBadge.textContent = isSpeechMuted ? 'Voice is muted' : 'Spoken feedback ready';
      }
    }
  }

  // Speech speed and repeat cooldown are shared with the Voice & Accessibility page.
  [[speechRateSelect, 'ai_person_speech_rate'], [speechCooldownSelect, 'ai_person_speech_cooldown']].forEach(function (pair) {
    const select = pair[0];
    const key = pair[1];
    if (!select) return;
    try {
      const saved = localStorage.getItem(key);
      if (saved && Array.prototype.some.call(select.options, function (o) { return o.value === saved; })) {
        select.value = saved;
      }
    } catch (e) {}
    select.addEventListener('change', function () {
      try { localStorage.setItem(key, select.value); } catch (e) {}
    });
  });

  if (audioModeSelect) {
    audioModeSelect.value = audioMode;
    audioModeSelect.addEventListener('change', function () {
      audioMode = audioModeSelect.value;
      try {
        localStorage.setItem('ai_person_audio_mode', audioMode);
      } catch (e) {}
      syncAudioMode();
    });
  }
  syncAudioMode();

  const offscreenCanvas = document.createElement('canvas');
  const offscreenCtx = offscreenCanvas.getContext('2d');
  const overlayCtx = overlay.getContext('2d');

  // Initial speech synthesis check
  if (!hasSupportedSpeech) {
    if (speechStatusBadge) {
      speechStatusBadge.className = 'badge badge--warning';
      speechStatusBadge.textContent = 'Spoken feedback unavailable';
    }
    if (muteBtn) muteBtn.disabled = true;
    if (repeatBtn) repeatBtn.disabled = true;
  }

  // SFace Certainty Tiers, relative to the server's thresholds (match_threshold in each answer,
  // docs/testing-and-evaluation.md §4): Unrecognized Visitor below the uncertain band,
  // Borderline / Low Light inside it, Confident Match from the cutoff, High-Certainty Match
  // 0.15 above it.
  function normalizeCertainty(sim, cutoff = 0.51, lower = 0.40) {
    if (sim === null || sim === undefined || isNaN(sim) || sim <= 0) return 0;
    const high = Math.min(cutoff + 0.15, 0.99);
    if (sim < lower) return Math.max(0, (sim / lower) * 0.49);
    if (sim < cutoff) return 0.50 + ((sim - lower) / (cutoff - lower)) * 0.19;
    if (sim <= high) return 0.70 + ((sim - cutoff) / (high - cutoff)) * 0.19;
    return Math.min(1.0, 0.90 + ((sim - high) / (1 - high)) * 0.10);
  }

  // The gauge displays the raw SFace similarity, rather than a transformed probability.
  const DIAL_CIRCUMFERENCE = 301.59;

  function updateConfidenceDial(sim, matchState) {
    if (!confidenceDialRing || !confidenceDialText || !confidenceZoneBadge) return;

    if (matchState == null || sim === null || sim === undefined || isNaN(sim)) {
      confidenceDialRing.setAttribute('stroke-dashoffset', DIAL_CIRCUMFERENCE.toString());
      confidenceDialRing.setAttribute('class', 'confidence-dial-ring');
      confidenceDialText.textContent = '—';
      confidenceZoneBadge.className = 'badge badge--neutral';
      confidenceZoneBadge.textContent = matchState === 'no-face' ? 'No face detected' : 'Waiting for a scan';
      return;
    }

    // Show the actual SFace similarity value; it is not a calibrated probability.
    const normPct = Math.max(0, Math.min(1, Number(sim) || 0));
    const offset = DIAL_CIRCUMFERENCE * (1 - normPct);
    confidenceDialRing.setAttribute('stroke-dashoffset', offset.toFixed(2));
    confidenceDialText.textContent = `${(normPct * 100).toFixed(0)}%`;

    if (matchState === 'recognized') {
      confidenceDialRing.setAttribute('class', 'confidence-dial-ring confidence-dial-ring--green');
      confidenceZoneBadge.className = 'badge badge--success';
      confidenceZoneBadge.textContent = 'Person matched';
    } else if (matchState === 'uncertain') {
      confidenceDialRing.setAttribute('class', 'confidence-dial-ring confidence-dial-ring--amber');
      confidenceZoneBadge.className = 'badge badge--warning';
      confidenceZoneBadge.textContent = 'Could not confirm';
    } else {
      confidenceDialRing.setAttribute('class', 'confidence-dial-ring confidence-dial-ring--red');
      confidenceZoneBadge.className = 'badge badge--danger';
      confidenceZoneBadge.textContent = 'No registered match';
    }
  }

  let smoothedBoxes = {};
  let lastSweepTimestamp = 0;

  function triggerResultSweep() {
    const now = Date.now();
    if (now - lastSweepTimestamp < 1200) return;
    lastSweepTimestamp = now;

    const panel = document.querySelector('.observation-panel');
    if (panel) {
      panel.classList.remove('is-recognized', 'observation-panel--scanning');
      void panel.offsetWidth;
      panel.classList.add('is-recognized');
    }
  }

  function clearOverlay() {
    overlayCtx.clearRect(0, 0, overlay.width, overlay.height);
  }

  function resetResults() {
    smoothedBoxes = {};
    clearOverlay();
    if (resultPerson) resultPerson.innerHTML = '<span class="badge badge--neutral">Start the camera to begin</span>';
    if (latestAnnouncementText) latestAnnouncementText.textContent = 'Start the camera to begin. Recognition updates will appear here.';
    if (repeatBtn) repeatBtn.disabled = true;
    if (resultSimilarity) resultSimilarity.textContent = '—';
    if (resultFacesCount) resultFacesCount.textContent = '0';
    if (telemetryKnownCount) telemetryKnownCount.textContent = '0';
    if (telemetryUnknownCount) telemetryUnknownCount.textContent = '0';
    updateConfidenceDial(null);
    if (resultLatency) resultLatency.textContent = '—';
    if (resultExpression) resultExpression.innerHTML = '<span class="badge badge--neutral">Awaiting scan</span>';
    if (facesDetailContainer) facesDetailContainer.hidden = true;
    if (facesDetailList) facesDetailList.innerHTML = '';
    if (emotionBarsContainer) emotionBarsContainer.hidden = true;
    if (emotionBarsList) emotionBarsList.innerHTML = '';
    if (announcement) announcement.textContent = 'Ready for face recognition.';
    previousPeopleInScene = [];
  }

  function captureAnnotatedSnapshot() {
    if (!video || !video.videoWidth || !video.videoHeight) return;

    const snapCanvas = document.createElement('canvas');
    snapCanvas.width = video.videoWidth;
    snapCanvas.height = video.videoHeight;
    const snapCtx = snapCanvas.getContext('2d');

    // Draw camera frame
    snapCtx.drawImage(video, 0, 0, snapCanvas.width, snapCanvas.height);

    // Composite overlay annotations if available
    if (overlay && overlay.width && overlay.height) {
      snapCtx.drawImage(overlay, 0, 0, snapCanvas.width, snapCanvas.height);
    }

    // Timestamp & watermark banner
    snapCtx.fillStyle = 'rgba(0, 0, 0, 0.65)';
    snapCtx.fillRect(10, snapCanvas.height - 35, 340, 25);
    snapCtx.font = 'bold 12px sans-serif';
    snapCtx.fillStyle = '#ffffff';
    const nowStr = new Date().toISOString().replace('T', ' ').substring(0, 19);
    snapCtx.fillText(`AARVI • ${nowStr}`, 18, snapCanvas.height - 18);

    const dataUrl = snapCanvas.toDataURL('image/png');
    const a = document.createElement('a');
    a.href = dataUrl;
    a.download = `recognition-snapshot-${Date.now()}.png`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
  }

  function setCameraControlsState(isOn) {
    recognizeBtn.disabled = !isOn || isProcessing;
    liveToggle.disabled = !isOn;
    if (snapshotBtn) snapshotBtn.disabled = !isOn;
    if (!isOn) {
      if (liveToggle.checked) {
        liveToggle.checked = false;
      }
      stopLiveRecognition();
      resetResults();
      overlay.hidden = true;
      cancelSpeech();
      if (recognitionModeBadge) {
        recognitionModeBadge.className = 'badge badge--neutral';
        recognitionModeBadge.textContent = 'Ready when you are';
      }
      if (resultPerson) resultPerson.innerHTML = '<span class="badge badge--neutral">Start the camera to begin</span>';
      if (resultExpression) resultExpression.innerHTML = '<span class="badge badge--neutral">Awaiting camera</span>';
    } else {
      overlay.hidden = false;
      if (latestAnnouncementText) latestAnnouncementText.textContent = 'Camera is ready. Choose a scan or turn on continuous recognition.';
      if (recognitionModeBadge && !liveToggle.checked) {
        recognitionModeBadge.className = 'badge badge--neutral';
        recognitionModeBadge.textContent = 'Camera ready';
      }
      if (resultPerson) resultPerson.innerHTML = '<span class="badge badge--neutral">Choose Recognize Face or turn on continuous mode</span>';
      if (resultExpression) resultExpression.innerHTML = '<span class="badge badge--neutral">Awaiting scan</span>';
    }
  }

  // Observe camera status changes from camera.js
  if (cameraStatus) {
    const observer = new MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        if (mutation.type === 'attributes' && mutation.attributeName === 'data-state') {
          const state = cameraStatus.getAttribute('data-state');
          setCameraControlsState(state === 'on');
        }
      });
    });
    observer.observe(cameraStatus, { attributes: true });
  }

  function captureVideoFrame() {
    if (!video || video.videoWidth === 0 || video.videoHeight === 0) {
      return null;
    }
    offscreenCanvas.width = video.videoWidth;
    offscreenCanvas.height = video.videoHeight;
    offscreenCtx.drawImage(video, 0, 0, video.videoWidth, video.videoHeight);
    return offscreenCanvas.toDataURL('image/jpeg', 0.85);
  }

  // Natural language mapping for visible facial expressions
  function formatExpressionText(exprObj) {
    if (!exprObj) return null;
    // Live streams send stable_label: the expression held over recent frames, or null while
    // it flickers. Single images and older servers fall back to this frame's label.
    const label = exprObj.stable_label !== undefined
      ? exprObj.stable_label
      : (exprObj.status === 'classified' ? exprObj.label : null);
    if (!label) {
      return null;
    }
    const map = {
      happy: 'smiling',
      neutral: 'neutral',
      sad: 'sad',
      surprised: 'surprised',
      angry: 'frowning or angry',
      fearful: 'fearful',
    };
    return map[label.toLowerCase()] || label;
  }

  // Generate accessible, honest announcement message
  function generateAnnouncement(data) {
    if (!data || data.faces_count === 0) {
      if (previousPeopleInScene.length > 0) {
        return 'No face is in view right now.';
      }
      return null;
    }

    const faces = data.faces || [];
    const recognized = faces.filter(f => f.status === 'recognized');
    const uncertain = faces.filter(f => f.status === 'uncertain' && !f.confirming);
    const confirming = faces.filter(f => f.confirming);
    const unknown = faces.filter(f => f.status === 'unknown');

    // 1. Single face scene
    if (faces.length === 1) {
      const f = faces[0];
      const exprText = formatExpressionText(f.expression);

      if (f.status === 'recognized') {
        if (exprText) {
          return `Recognized ${f.name}. Estimated visible expression: ${exprText}.`;
        }
        return `Recognized ${f.name}.`;
      }

      if (f.confirming) {
        return null; // quiet until the name is confirmed or ruled out
      }
      if (f.status === 'uncertain') {
        return 'I couldn’t confirm who this is. Try again with a clearer view.';
      }

      // Unknown face
      if (exprText) {
        return `Person not recognized. Estimated visible expression: ${exprText}.`;
      }
      return 'Person not recognized.';
    }

    // 2. Multiple faces scene
    const parts = [];
    if (recognized.length > 0) {
      const names = recognized.map(f => f.name).join(' and ');
      parts.push(`Recognized ${names}`);
    }
    if (unknown.length > 0) {
      parts.push(`${unknown.length} person${unknown.length > 1 ? 's' : ''} not recognized`);
    }
    if (uncertain.length > 0) {
      parts.push(`${uncertain.length} person with uncertain identity`);
    }
    if (confirming.length > 0) {
      parts.push(`${confirming.length} ${confirming.length > 1 ? 'people' : 'person'} still being identified`);
    }

    return `Detected ${faces.length} people: ${parts.join(', ')}.`;
  }

  // Voice synthesis executor with queue cancellation
  function speakAnnouncement(text, forceRepeat = false) {
    if (!text) return;

    if (latestAnnouncementText) {
      latestAnnouncementText.textContent = text;
    }
    if (repeatBtn) {
      repeatBtn.disabled = false;
    }
    if (announcement) {
      announcement.textContent = text;
    }

    if (audioMode === 'aria') {
      // Screen reader mode: silence Web Speech API, route cleanly through polite aria-live
      if (hasSupportedSpeech) {
        try { window.speechSynthesis.cancel(); } catch (e) {}
      }
      lastSpokenMessage = text;
      lastSpokenTime = Date.now();
      return;
    }

    if (!hasSupportedSpeech || isSpeechMuted) {
      lastSpokenMessage = text;
      lastSpokenTime = Date.now();
      return;
    }

    try {
      window.speechSynthesis.cancel(); // Single utterance only: cancel any pending queue

      const utterance = new SpeechSynthesisUtterance(text);
      const rate = speechRateSelect ? parseFloat(speechRateSelect.value) : 1.0;
      utterance.rate = isNaN(rate) ? 1.0 : Math.max(0.5, Math.min(2.0, rate));
      utterance.pitch = 1.0;
      utterance.lang = 'en-US';

      // Waveform Visualizer Real-Time Amplitude Variance ([B5] Issue #18)
      let waveformAnimFrame = null;
      function startWaveformVariance() {
        if (!audioWaveform) return;
        audioWaveform.classList.add('is-speaking');
        const bars = audioWaveform.querySelectorAll('.waveform-bar');
        if (bars.length === 0) return;
        if (waveformAnimFrame) return;

        function renderFrame() {
          if (!audioWaveform || !audioWaveform.classList.contains('is-speaking')) {
            waveformAnimFrame = null;
            return;
          }
          const t = Date.now() / 130;
          for (let i = 0; i < bars.length; i++) {
            const harmonic = Math.sin(t * 1.3 + i * 0.65) * 0.35 + Math.cos(t * 2.2 + i * 0.4) * 0.25;
            const jitter = (Math.random() - 0.5) * 0.2;
            const norm = Math.max(0.18, Math.min(1.0, 0.55 + harmonic + jitter));
            bars[i].style.height = `${Math.round(norm * 26)}px`;
          }
          waveformAnimFrame = requestAnimationFrame(renderFrame);
        }
        waveformAnimFrame = requestAnimationFrame(renderFrame);
      }

      function stopWaveformVariance() {
        if (waveformAnimFrame) {
          cancelAnimationFrame(waveformAnimFrame);
          waveformAnimFrame = null;
        }
        if (audioWaveform) {
          audioWaveform.classList.remove('is-speaking');
          const bars = audioWaveform.querySelectorAll('.waveform-bar');
          bars.forEach(b => { b.style.height = '6px'; });
        }
      }

      // Redesign: Animated Audio Waveform hooks
      utterance.onstart = function () {
        startWaveformVariance();
        if (speechStatusBadge && audioMode !== 'aria') {
          speechStatusBadge.className = 'badge badge--primary';
          speechStatusBadge.textContent = 'Speaking result';
        }
      };
      utterance.onend = function () {
        stopWaveformVariance();
        if (speechStatusBadge && audioMode !== 'aria') {
          speechStatusBadge.className = 'badge badge--success';
          speechStatusBadge.textContent = isSpeechMuted ? 'Voice muted' : 'Result spoken aloud';
        }
      };
      utterance.onerror = function () {
        stopWaveformVariance();
        if (speechStatusBadge && audioMode !== 'aria') {
          speechStatusBadge.className = 'badge badge--warning';
          speechStatusBadge.textContent = 'Voice unavailable';
        }
      };

      window.speechSynthesis.speak(utterance);
      lastSpokenMessage = text;
      lastSpokenTime = Date.now();
    } catch (err) {
      console.warn('SpeechSynthesis error:', err);
      if (audioWaveform) {
        audioWaveform.classList.remove('is-speaking');
      }
    }
  }

  function cancelSpeech() {
    if (audioWaveform) {
      audioWaveform.classList.remove('is-speaking');
      const bars = audioWaveform.querySelectorAll('.waveform-bar');
      bars.forEach(b => { b.style.height = '6px'; });
    }
    if (hasSupportedSpeech) {
      try {
        window.speechSynthesis.cancel();
      } catch (e) {
        // ignore
      }
    }
  }

  // Duplicate suppression and cooldown decision logic
  function processSpeechPolicy(data) {
    if (data && data.liveness && data.liveness.status !== 'verified') {
      previousPeopleInScene = [];
      liveProofStreamId = null;
      liveProofExpiresAt = 0;
      livenessRetryAt = Date.now() + 5000;
      const message = data.liveness.status === 'required'
        ? (data.fromCamera
          ? 'The live check ran out of time. Please try again.'
          : 'AARVI cannot identify a person from a still image. Turn on the camera and follow the spoken live check.')
        : 'AARVI could not confirm a live person. Move away from photos or screens and follow the spoken direction.';
      speakAnnouncement(message, true);
      return;
    }
    const newAnnouncement = generateAnnouncement(data);
    if (!newAnnouncement) {
      previousPeopleInScene = [];
      return;
    }

    const currentPeople = (data.faces || []).map(f => {
      if (f.status === 'recognized') return `person_${f.person_id}`;
      if (f.status === 'uncertain') return 'uncertain';
      return 'unknown';
    });

    // Check if new person entered the scene
    const hasNewPerson = currentPeople.some(p => !previousPeopleInScene.includes(p));
    const isFirstDetection = previousPeopleInScene.length === 0;

    let announcementToSpeak = newAnnouncement;
    if (hasNewPerson && !isFirstDetection) {
      const newRecognizedNames = (data.faces || [])
        .filter(f => f.status === 'recognized' && !previousPeopleInScene.includes(`person_${f.person_id}`))
        .map(f => f.name);
      const newUnknowns = currentPeople.filter(p => (p === 'unknown' || p === 'uncertain') && !previousPeopleInScene.includes(p));
      if (newRecognizedNames.length > 0) {
        announcementToSpeak = `${newRecognizedNames.join(' and ')} entered the view. ${newAnnouncement}`;
      } else if (newUnknowns.length > 0) {
        announcementToSpeak = `A new visitor entered the view. ${newAnnouncement}`;
      }
    }

    previousPeopleInScene = currentPeople;

    const now = Date.now();
    const cooldownMs = speechCooldownSelect ? parseInt(speechCooldownSelect.value, 10) : 6000;
    const elapsed = now - lastSpokenTime;

    // Policy:
    // 1. If a new person entered: announce immediately
    // 2. If message changed and at least 3s passed: announce change
    // 3. If exact same message: announce only if cooldown has expired
    if (hasNewPerson) {
      speakAnnouncement(announcementToSpeak);
    } else if (announcementToSpeak !== lastSpokenMessage) {
      if (elapsed >= 3000) {
        speakAnnouncement(announcementToSpeak);
      }
    } else if (elapsed >= cooldownMs) {
      speakAnnouncement(announcementToSpeak);
    }
  }

  // Draw overlay annotations with modern HUD corner brackets and landmarks ([B4] Issue #17)
  function drawDetections(faces, imageWidth, imageHeight) {
    overlay.width = imageWidth;
    overlay.height = imageHeight;
    clearOverlay();

    const isReduced = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const pulseFactor = isReduced ? 0.5 : (0.5 + 0.5 * Math.sin(Date.now() / 220));
    const glowBlur = Math.round(6 + pulseFactor * 8);

    faces.forEach(function (face, idx) {
      const rawBox = face.box;
      const status = face.status;
      const name = face.name || 'Unknown';
      const sim = face.similarity ? (face.similarity * 100).toFixed(0) + '%' : '';

      // Frame-to-frame coordinate smoothing (lerp interpolation)
      const key = face.person_id ? `person_${face.person_id}` : `face_${idx}`;
      let box = Object.assign({}, rawBox);
      if (smoothedBoxes[key] && !isReduced) {
        const prev = smoothedBoxes[key];
        const alpha = 0.55;
        box.x = Math.round(prev.x + (rawBox.x - prev.x) * alpha);
        box.y = Math.round(prev.y + (rawBox.y - prev.y) * alpha);
        box.width = Math.round(prev.width + (rawBox.width - prev.width) * alpha);
        box.height = Math.round(prev.height + (rawBox.height - prev.height) * alpha);
      }
      smoothedBoxes[key] = box;

      let exprSnippet = '';
      if (face.expression && face.expression.status === 'classified' && face.expression.label) {
        const exprName = face.expression.label.charAt(0).toUpperCase() + face.expression.label.slice(1);
        const exprConf = (face.expression.confidence * 100).toFixed(0);
        exprSnippet = ` | ${exprName} (${exprConf}%)`;
      } else if (face.expression && face.expression.status === 'uncertain') {
        exprSnippet = ' | Expr: Uncertain';
      }

      let color = '#f43f5e'; // neon coral for unknown
      let label = `Unknown${exprSnippet}`;
      if (status === 'recognized') {
        color = '#10b981'; // neon emerald for recognized
        label = `${name} (${sim})${exprSnippet}`;
      } else if (status === 'uncertain') {
        color = '#f59e0b'; // neon amber for uncertain
        label = face.confirming ? `Checking…${exprSnippet}` : `Uncertain (${sim})${exprSnippet}`;
      }

      // 1. Draw Subtle Translucent Box
      overlayCtx.fillStyle = color === '#10b981' ? 'rgba(16, 185, 129, 0.08)' : (color === '#f59e0b' ? 'rgba(245, 158, 11, 0.08)' : 'rgba(244, 63, 94, 0.08)');
      overlayCtx.fillRect(box.x, box.y, box.width, box.height);

      overlayCtx.lineWidth = 1;
      overlayCtx.strokeStyle = color;
      overlayCtx.shadowBlur = glowBlur;
      overlayCtx.shadowColor = color;
      overlayCtx.strokeRect(box.x, box.y, box.width, box.height);

      // 2. Draw Futuristic HUD Corner Brackets (Targeting Reticle)
      const cornerLen = Math.max(12, Math.min(box.width, box.height) * 0.22);
      overlayCtx.lineWidth = Math.max(3, Math.round(imageWidth / 220));
      overlayCtx.strokeStyle = color;
      overlayCtx.lineCap = 'round';
      overlayCtx.shadowBlur = glowBlur;
      overlayCtx.shadowColor = color;

      // Top-Left corner
      overlayCtx.beginPath();
      overlayCtx.moveTo(box.x, box.y + cornerLen);
      overlayCtx.lineTo(box.x, box.y);
      overlayCtx.lineTo(box.x + cornerLen, box.y);
      overlayCtx.stroke();

      // Top-Right corner
      overlayCtx.beginPath();
      overlayCtx.moveTo(box.x + box.width - cornerLen, box.y);
      overlayCtx.lineTo(box.x + box.width, box.y);
      overlayCtx.lineTo(box.x + box.width, box.y + cornerLen);
      overlayCtx.stroke();

      // Bottom-Left corner
      overlayCtx.beginPath();
      overlayCtx.moveTo(box.x, box.y + box.height - cornerLen);
      overlayCtx.lineTo(box.x, box.y + box.height);
      overlayCtx.lineTo(box.x + cornerLen, box.y + box.height);
      overlayCtx.stroke();

      // Bottom-Right corner
      overlayCtx.beginPath();
      overlayCtx.moveTo(box.x + box.width - cornerLen, box.y + box.height);
      overlayCtx.lineTo(box.x + box.width, box.y + box.height);
      overlayCtx.lineTo(box.x + box.width, box.y + box.height - cornerLen);
      overlayCtx.stroke();

      // Center crosshair tickmarks (Targeting HUD)
      const cx = Math.round(box.x + box.width / 2);
      const cy = Math.round(box.y + box.height / 2);
      const tick = Math.max(5, Math.round(Math.min(box.width, box.height) * 0.05));
      overlayCtx.beginPath();
      overlayCtx.moveTo(cx - tick, cy); overlayCtx.lineTo(cx + tick, cy);
      overlayCtx.moveTo(cx, cy - tick); overlayCtx.lineTo(cx, cy + tick);
      overlayCtx.stroke();

      // Reset glow blur for landmarks and badges
      overlayCtx.shadowBlur = 0;

      // 3. Draw 5 Facial Landmark Points if available
      if (face.landmarks && Array.isArray(face.landmarks)) {
        face.landmarks.forEach(function (pt) {
          overlayCtx.beginPath();
          overlayCtx.arc(pt[0], pt[1], Math.max(3, Math.round(imageWidth / 280)), 0, 2 * Math.PI);
          overlayCtx.fillStyle = '#38bdf8';
          overlayCtx.shadowColor = '#38bdf8';
          overlayCtx.shadowBlur = 8;
          overlayCtx.fill();
          overlayCtx.shadowBlur = 0;
        });
      }

      // 4. Draw Label Badge with rounded container
      const fontSize = Math.max(13, Math.round(imageWidth / 38));
      overlayCtx.font = `bold ${fontSize}px "Segoe UI", system-ui, sans-serif`;
      const textWidth = overlayCtx.measureText(label).width;
      const pad = 7;
      const labelX = box.x;
      const labelY = Math.max(fontSize + pad * 2, box.y - 8);

      overlayCtx.fillStyle = color;
      overlayCtx.beginPath();
      overlayCtx.roundRect(labelX, labelY - fontSize - pad, textWidth + pad * 2, fontSize + pad * 1.5, 4);
      overlayCtx.fill();

      overlayCtx.fillStyle = '#ffffff';
      overlayCtx.fillText(label, labelX + pad, labelY - pad / 2);
    });
  }

  // Update UI stats and results
  function updateResultsUI(data) {
    if (resultFacesCount) {
      resultFacesCount.textContent = data.faces_count;
    }
    if (resultLatency) {
      resultLatency.textContent = `${data.processing_time_ms} ms`;
    }

    if (data.faces_count === 0) {
      const liveCheckFailed = Boolean(data.liveness && data.liveness.status !== 'verified');
      const liveCheckRequired = liveCheckFailed && data.liveness.status === 'required';
      if (!liveToggle.checked && recognitionModeBadge) {
        recognitionModeBadge.textContent = liveCheckFailed
          ? (liveCheckRequired ? 'Live check required' : 'Live check not confirmed')
          : 'No face detected';
      }
      clearOverlay();
      if (resultPerson) {
        const message = liveCheckFailed
          ? (liveCheckRequired
            ? 'Turn on the camera and follow the spoken live check.'
            : 'Follow the spoken direction and try the live check again.')
          : 'No face detected. Move into view and try again.';
        resultPerson.innerHTML = `<span class="badge badge--neutral">${message}</span>`;
      }
      if (resultSimilarity) resultSimilarity.textContent = '—';
      if (resultExpression) resultExpression.innerHTML = '<span class="badge badge--neutral">—</span>';
      if (telemetryKnownCount) telemetryKnownCount.textContent = liveCheckFailed ? '—' : '0';
      if (telemetryUnknownCount) telemetryUnknownCount.textContent = liveCheckFailed ? '—' : '0';
      if (resultFacesCount && liveCheckFailed) resultFacesCount.textContent = '—';
      updateConfidenceDial(null, liveCheckFailed ? null : 'no-face');
      if (facesDetailContainer) facesDetailContainer.hidden = true;
      if (facesDetailList) facesDetailList.innerHTML = '';
      if (emotionBarsContainer) emotionBarsContainer.hidden = true;
      if (emotionBarsList) emotionBarsList.innerHTML = '';
      processSpeechPolicy(data);
      return;
    }

    const faces = data.faces || [];
    const recognizedList = faces.filter(f => f.status === 'recognized');
    const uncertainList = faces.filter(f => f.status === 'uncertain');
    const unknownList = faces.filter(f => f.status === 'unknown');

    if (!liveToggle.checked && recognitionModeBadge) {
      recognitionModeBadge.textContent = recognizedList.length > 0
        ? 'Person recognized'
        : uncertainList.length > 0 ? 'Could not confirm' : 'No registered match';
    }

    if (telemetryKnownCount) telemetryKnownCount.textContent = recognizedList.length.toString();
    if (telemetryUnknownCount) telemetryUnknownCount.textContent = (uncertainList.length + unknownList.length).toString();

    let personHtml = '';
    if (recognizedList.length > 0) {
      updateConfidenceDial(recognizedList[0].similarity, 'recognized');
      personHtml = recognizedList
        .map(f => `<span class="badge badge--success badge--recognized-pulse">${escapeHtml(f.name)} (${(f.similarity * 100).toFixed(0)}%)</span>`)
        .join(' ');
      if (resultSimilarity) {
        resultSimilarity.textContent = `${(recognizedList[0].similarity * 100).toFixed(1)}%`;
      }
      let panMatch = 0;
      if (recognizedList[0] && recognizedList[0].box && video && (video.videoWidth || overlay.width)) {
        const frameW = video.videoWidth || overlay.width;
        if (window.AIAudioFeedback && window.AIAudioFeedback.calculatePan) {
          panMatch = window.AIAudioFeedback.calculatePan(recognizedList[0].box.x, recognizedList[0].box.width, frameW);
        }
      }
      if (window.AIAudioFeedback) {
        window.AIAudioFeedback.playMatch(recognizedList[0].person_id, panMatch);
      }
      // Trigger laser-sweep HUD reveal animation ([B3] Issue #16)
      triggerResultSweep();
    } else if (uncertainList.length > 0) {
      updateConfidenceDial(uncertainList[0].similarity, 'uncertain');
      personHtml = `<span class="badge badge--warning">We couldn’t confirm this person. Try a clearer view.</span>`;
      if (resultSimilarity) {
        resultSimilarity.textContent = `${(uncertainList[0].similarity * 100).toFixed(1)}%`;
      }
    } else {
      updateConfidenceDial(unknownList.length > 0 ? (unknownList[0].similarity || 0) : 0, 'unknown');
      personHtml = `<span class="badge badge--danger">No registered person matched</span>`;
      if (resultSimilarity && unknownList[0]) {
        resultSimilarity.textContent = unknownList[0].similarity > 0 ? `${(unknownList[0].similarity * 100).toFixed(1)}%` : '—';
      }
      let panUnknown = 0;
      if (unknownList[0] && unknownList[0].box && video && (video.videoWidth || overlay.width)) {
        const frameW = video.videoWidth || overlay.width;
        if (window.AIAudioFeedback && window.AIAudioFeedback.calculatePan) {
          panUnknown = window.AIAudioFeedback.calculatePan(unknownList[0].box.x, unknownList[0].box.width, frameW);
        }
      }
      if (window.AIAudioFeedback && unknownList.length > 0) {
        window.AIAudioFeedback.playUnknown(panUnknown);
      }
    }

    // Expression UI update
    if (resultExpression && faces.length > 0) {
      const primaryExpr = faces[0].expression;
      if (primaryExpr && primaryExpr.status === 'classified' && primaryExpr.label) {
        const exprKey = primaryExpr.label.toLowerCase();
        const exprName = primaryExpr.label.charAt(0).toUpperCase() + primaryExpr.label.slice(1);
        const exprPct = (primaryExpr.confidence * 100).toFixed(0);
        resultExpression.innerHTML = `<span class="badge badge--expr-${exprKey}">${exprName} (${exprPct}%)</span>`;
      } else if (primaryExpr && primaryExpr.status === 'uncertain') {
        const candidate = primaryExpr.candidate ? ` (${primaryExpr.candidate})` : '';
        resultExpression.innerHTML = `<span class="badge badge--warning">Uncertain${candidate}</span>`;
      } else {
        resultExpression.innerHTML = '<span class="badge badge--neutral">Unusable crop</span>';
      }

      // Auto-save snapshot on high-confidence recognition ([C9] Issue #34)
      if (autoSnapshotToggle && autoSnapshotToggle.checked && recognizedList.length > 0 && recognizedList[0].similarity >= 0.70) {
        const nowTime = Date.now();
        if (nowTime - lastAutoSnapshotTime >= 8000) {
          lastAutoSnapshotTime = nowTime;
          setTimeout(captureAnnotatedSnapshot, 100);
        }
      }

      // Redesign: Dynamic Emotion Softmax Probability Bars
      if (emotionBarsContainer && emotionBarsList && primaryExpr && primaryExpr.scores) {
        const scores = primaryExpr.scores;
        const sorted = Object.entries(scores).sort(function (a, b) { return b[1] - a[1]; }).slice(0, 4);
        if (sorted.length > 0) {
          emotionBarsContainer.hidden = false;
          emotionBarsList.innerHTML = sorted.map(function (pair) {
            const label = pair[0];
            const val = pair[1];
            const pct = Math.round(val * 100);
            const isTop = label.toLowerCase() === (primaryExpr.label || '').toLowerCase();
            return '<div class="emotion-bar-item">' +
              '<span class="emotion-bar-label">' + label + '</span>' +
              '<div class="emotion-bar-track">' +
                '<div class="emotion-bar-fill' + (isTop ? ' emotion-bar-fill--top emotion-bar-fill--dominant' : '') + '" style="width: ' + pct + '%"></div>' +
              '</div>' +
              '<span class="emotion-bar-pct">' + pct + '%</span>' +
            '</div>';
          }).join('');
        } else {
          emotionBarsContainer.hidden = true;
        }
      } else if (emotionBarsContainer) {
        emotionBarsContainer.hidden = true;
      }
    }

    if (resultPerson) {
      resultPerson.innerHTML = personHtml;
    }

    // Phase 6: Multi-face detailed breakdown cards
    if (facesDetailContainer && facesDetailList) {
      facesDetailContainer.hidden = false;
      facesDetailList.innerHTML = faces.map(function (face, idx) {
        let statusBadge = '';
        if (face.status === 'recognized') {
          const sim = face.similarity ? ` (${(face.similarity * 100).toFixed(1)}%)` : '';
          statusBadge = `<span class="badge badge--success">Recognized: ${escapeHtml(face.name || 'Person')}${sim}</span>`;
        } else if (face.status === 'uncertain') {
          const sim = face.similarity ? ` (${(face.similarity * 100).toFixed(1)}%)` : '';
          statusBadge = `<span class="badge badge--warning">Uncertain match${sim}</span>`;
        } else {
          statusBadge = `<span class="badge badge--danger">Unknown person</span>`;
        }

        let exprBadge = '';
        if (face.expression && face.expression.status === 'classified' && face.expression.label) {
          const exprKey = face.expression.label.toLowerCase();
          const exprName = face.expression.label.charAt(0).toUpperCase() + face.expression.label.slice(1);
          const exprPct = (face.expression.confidence * 100).toFixed(0);
          exprBadge = `<span class="badge badge--expr-${exprKey}">${exprName} (${exprPct}%)</span>`;
        } else if (face.expression && face.expression.status === 'uncertain') {
          exprBadge = `<span class="badge badge--warning">Expression uncertain</span>`;
        } else {
          exprBadge = `<span class="badge badge--neutral">Expression unclassified</span>`;
        }

        const box = face.box || {};
        const boxLabel = box.width ? `<span class="badge badge--pill">${box.width}&times;${box.height}px</span>` : '';

        return `<div class="face-detail-card">
          <div class="face-detail-card__identity">
            <span>Face #${idx + 1}: </span>
            ${statusBadge}
            ${boxLabel}
          </div>
          <div class="face-detail-card__expression">
            ${exprBadge}
          </div>
        </div>`;
      }).join('');
    }

    // Dispatch announcement policy
    processSpeechPolicy(data);

    // Periodically check for recurrent unknown face enrollment recommendations ([C14] Issue #39)
    checkUnknownSuggestions();
  }

  function showLivenessStatus(message) {
    if (recognitionModeBadge) {
      recognitionModeBadge.className = 'badge badge--neutral';
      recognitionModeBadge.textContent = message;
    }
    if (resultPerson) {
      const badge = document.createElement('span');
      badge.className = 'badge badge--neutral';
      badge.textContent = message;
      resultPerson.replaceChildren(badge);
    }
    if (resultFacesCount) resultFacesCount.textContent = '—';
    if (resultLatency) resultLatency.textContent = '—';
    if (resultSimilarity) resultSimilarity.textContent = '—';
    if (resultExpression) resultExpression.textContent = '—';
    if (telemetryKnownCount) telemetryKnownCount.textContent = '—';
    if (telemetryUnknownCount) telemetryUnknownCount.textContent = '—';
    if (facesDetailContainer) facesDetailContainer.hidden = true;
    if (facesDetailList) facesDetailList.replaceChildren();
    if (emotionBarsContainer) emotionBarsContainer.hidden = true;
    if (emotionBarsList) emotionBarsList.replaceChildren();
    clearOverlay();
    updateConfidenceDial(null, null);
  }

  // Live identity checks use the same bounded HTTP challenge flow as the React app.
  var rateLimitBackoffMs = 0;

  function captureLivenessFrame() {
    if (!video || !video.videoWidth || !video.videoHeight || !offscreenCtx) return null;
    const scale = Math.min(1, 640 / Math.max(video.videoWidth, video.videoHeight));
    const width = Math.max(1, Math.round(video.videoWidth * scale));
    const height = Math.max(1, Math.round(video.videoHeight * scale));
    offscreenCanvas.width = width;
    offscreenCanvas.height = height;
    offscreenCtx.drawImage(video, 0, 0, width, height);
    return offscreenCanvas.toDataURL('image/jpeg', 0.65);
  }

  async function runLivenessChallenge(streamId, signal) {
    if (Date.now() < livenessRetryAt) return false;
    showLivenessStatus('Checking live response…');
    const challengeResponse = await fetch('/api/liveness/challenge', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ stream_id: streamId }),
      signal: signal
    });
    if (!challengeResponse.ok) throw new Error('Could not start the live identity check.');
    const challenge = await challengeResponse.json();
    speakAnnouncement(challenge.prompt, true);

    await new Promise(resolve => window.setTimeout(resolve, 900));
    const frames = [];
    for (let index = 0; index < LIVENESS_FRAME_COUNT; index++) {
      if (signal.aborted) return false;
      const frame = captureLivenessFrame();
      if (!frame) throw new Error('The camera is not ready for the live identity check.');
      frames.push(frame);
      await new Promise(resolve => window.setTimeout(resolve, LIVENESS_FRAME_INTERVAL_MS));
    }

    const verifyResponse = await fetch('/api/liveness/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        stream_id: streamId,
        challenge_id: challenge.challenge_id,
        frames: frames
      }),
      signal: signal
    });
    if (!verifyResponse.ok) throw new Error('Could not complete the live identity check.');
    const verification = await verifyResponse.json();
    if (!verification.verified) {
      liveProofExpiresAt = 0;
      livenessRetryAt = Date.now() + 5000;
      showLivenessStatus('Live check not confirmed. '
        + (verification.message || 'Follow the spoken direction and try again.'));
      speakAnnouncement(
        verification.message || 'AARVI could not confirm a live person. Please follow the spoken direction.',
        true
      );
      return false;
    }
    liveProofExpiresAt = Date.now() + (verification.expires_in_seconds || 0) * 1000 - PROOF_EXPIRY_MARGIN_MS;
    liveProofStreamId = streamId;
    livenessRetryAt = 0;
    return true;
  }

  // Single-flight request with backpressure and stale cancellation.
  async function performRecognition(imageDataUrl, originalWidth, originalHeight, streamId) {
    if (isProcessing) return;
    isProcessing = true;
    recognizeBtn.disabled = true;

    if (processingIndicator) {
      processingIndicator.hidden = false;
    }
    if (resultPerson && !liveToggle.checked) {
      resultPerson.innerHTML = '<span class="badge badge--primary">Scanning frame...</span>';
    }

    // Abort previous in-flight request if any
    if (activeAbortController) {
      try {
        activeAbortController.abort();
      } catch (e) {}
    }
    const abortController = new AbortController();
    activeAbortController = abortController;
    const reqId = ++activeRequestId;

    try {
      if (streamId && (streamId !== liveProofStreamId || Date.now() >= liveProofExpiresAt)) {
        const verified = await runLivenessChallenge(streamId, abortController.signal);
        if (reqId !== activeRequestId) return;
        if (!verified) return;
        imageDataUrl = captureVideoFrame() || imageDataUrl; // the first one predates the challenge
      }

      const sendFrame = () => fetch('/api/recognize', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(streamId ? { image: imageDataUrl, stream_id: streamId } : { image: imageDataUrl }),
        signal: abortController.signal,
      });
      let resp = await sendFrame();
      // Continuous mode gathers agreeing frames over its ticks; one scan has to send them itself (#92).
      for (let sent = 1; streamId && !liveToggle.checked && resp.status === 200; sent++) {
        const partial = await resp.clone().json();
        if (reqId !== activeRequestId) return;
        const needsAnotherFrame = (partial.faces || []).some(face =>
          face.confirmation && face.confirmation.state === 'pending' && sent <= face.confirmation.frames_required);
        if (!needsAnotherFrame) break;
        imageDataUrl = captureVideoFrame() || imageDataUrl;
        resp = await sendFrame();
      }

      if (resp.status === 429 || resp.status === 503) {
        // [D3] Rate limiting, and [I8] #148 a full recognition queue (503 + Retry-After)
        const retryAfterHeader = resp.headers.get('Retry-After');
        const retrySec = retryAfterHeader ? parseInt(retryAfterHeader, 10) : 2;
        rateLimitBackoffMs = Math.min((retrySec || 2) * 1000, 10000);
        if (announcement) announcement.textContent = `AARVI is busy. Please wait ${retrySec} seconds, then try again.`;
        if (!liveToggle.checked && recognitionModeBadge) recognitionModeBadge.textContent = 'Please try again shortly';
        return;
      }

      const data = await resp.json();

      // Guard against stale response if another request was triggered
      if (reqId !== activeRequestId) {
        return;
      }

      if (resp.status === 200 && data.status === 'ok') {
        data.faces = (data.faces || []).map(applyConfirmation);
        data.fromCamera = Boolean(streamId);
        // Each passing frame renews the server's proof.
        if (streamId && data.liveness && data.liveness.status === 'verified' && data.liveness.expires_in_seconds) {
          liveProofExpiresAt = Date.now() + data.liveness.expires_in_seconds * 1000 - PROOF_EXPIRY_MARGIN_MS;
        }
        updateResultsUI(data);
        drawDetections(data.faces, originalWidth, originalHeight);
      } else {
        if (announcement) announcement.textContent = 'This scan couldn’t be completed. Please try again.';
        if (!liveToggle.checked && recognitionModeBadge) recognitionModeBadge.textContent = 'Scan could not complete';
        if (resultPerson && !liveToggle.checked) {
          resultPerson.innerHTML = '<span class="badge badge--danger">Scan failed. Try again.</span>';
        }
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        return; // Normal cancellation
      }
      if (reqId === activeRequestId) {
        if (announcement) announcement.textContent = 'AARVI couldn’t complete the scan. Check your connection and try again.';
        if (!liveToggle.checked && recognitionModeBadge) recognitionModeBadge.textContent = 'Scan could not complete';
        if (resultPerson && !liveToggle.checked) {
          resultPerson.innerHTML = '<span class="badge badge--danger">Scan failed. Try again.</span>';
        }
      }
    } finally {
      if (reqId === activeRequestId) {
        isProcessing = false;
        if (processingIndicator) {
          processingIndicator.hidden = true;
        }
        const isCameraOn = cameraStatus && cameraStatus.getAttribute('data-state') === 'on';
        recognizeBtn.disabled = !isCameraOn;
      }
    }
  }

  function onRecognizeClick() {
    const dataUrl = captureVideoFrame();
    if (!dataUrl) {
      if (announcement) announcement.textContent = 'The camera is not ready yet. Wait a moment and try again.';
      return;
    }
    if (!liveToggle.checked && recognitionModeBadge) recognitionModeBadge.textContent = 'Checking this view…';
    const streamId = liveToggle.checked ? liveStreamId : newStreamId();
    if (!liveToggle.checked) {
      liveProofStreamId = null;
      liveProofExpiresAt = 0;
      livenessRetryAt = 0;
    }
    performRecognition(dataUrl, video.videoWidth, video.videoHeight, streamId);
  }

  function startLiveRecognition() {
    if (liveInterval) clearInterval(liveInterval);
    liveStreamId = newStreamId();
    liveProofStreamId = null;
    liveProofExpiresAt = 0;
    livenessRetryAt = 0;
    if (recognitionModeBadge) {
      recognitionModeBadge.className = 'badge badge--success';
      recognitionModeBadge.textContent = 'Live recognition on';
    }
    onRecognizeClick();
    // Processing loop: stream over WebSocket or fallback to HTTP POST polling
    liveInterval = setInterval(function () {
      if (!isProcessing) {
        const dataUrl = captureVideoFrame();
        if (dataUrl) {
          performRecognition(dataUrl, video.videoWidth, video.videoHeight, liveStreamId);
        }
      }
    }, 1200);
  }

  function stopLiveRecognition() {
    if (liveInterval) {
      clearInterval(liveInterval);
      liveInterval = null;
    }
    if (activeAbortController) {
      try {
        activeAbortController.abort();
      } catch (e) {}
      activeAbortController = null;
    }
    activeRequestId++;
    isProcessing = false;
    liveStreamId = null;
    liveProofStreamId = null;
    liveProofExpiresAt = 0;
    livenessRetryAt = 0;
    if (processingIndicator) {
      processingIndicator.hidden = true;
    }
    const isCameraOn = cameraStatus && cameraStatus.getAttribute('data-state') === 'on';
    if (recognitionModeBadge) {
      recognitionModeBadge.className = 'badge badge--neutral';
      recognitionModeBadge.textContent = isCameraOn ? 'Camera ready' : 'Ready when you are';
    }
    cancelSpeech();
  }

  // Event Listeners
  recognizeBtn.addEventListener('click', onRecognizeClick);

  liveToggle.addEventListener('change', function () {
    if (liveToggle.checked) {
      startLiveRecognition();
    } else {
      stopLiveRecognition();
    }
  });

  // Mute / Unmute speech toggle
  if (muteBtn) {
    muteBtn.addEventListener('click', function () {
      isSpeechMuted = !isSpeechMuted;
      muteBtn.setAttribute('aria-pressed', isSpeechMuted ? 'true' : 'false');

      if (isSpeechMuted) {
        cancelSpeech();
        if (muteBtnText) muteBtnText.textContent = 'Unmute voice';
        if (speechStatusBadge) {
          speechStatusBadge.className = 'badge badge--neutral';
          speechStatusBadge.textContent = 'Muted';
        }
      } else {
        if (muteBtnText) muteBtnText.textContent = 'Mute voice';
        if (speechStatusBadge) {
          speechStatusBadge.className = 'badge badge--success';
          speechStatusBadge.textContent = 'Spoken feedback ready';
        }
        if (lastSpokenMessage) {
          speakAnnouncement(lastSpokenMessage);
        }
      }
    });
  }

  // Manual repeat announcement button
  if (repeatBtn) {
    repeatBtn.addEventListener('click', function () {
      if (lastSpokenMessage) {
        speakAnnouncement(lastSpokenMessage, true);
      }
    });
  }

  // Static image testing support (with client-side scaling to prevent 413 errors)
  if (uploadInput) {
    uploadInput.addEventListener('change', function () {
      const file = uploadInput.files && uploadInput.files[0];
      if (!file) return;

      const reader = new FileReader();
      reader.onload = function (e) {
        const rawDataUrl = e.target.result;
        const img = new Image();
        img.onload = function () {
          const maxDim = 1280;
          let w = img.naturalWidth;
          let h = img.naturalHeight;

          if (w > maxDim || h > maxDim) {
            if (w > h) {
              h = Math.round((h * maxDim) / w);
              w = maxDim;
            } else {
              w = Math.round((w * maxDim) / h);
              h = maxDim;
            }
            offscreenCanvas.width = w;
            offscreenCanvas.height = h;
            offscreenCtx.drawImage(img, 0, 0, w, h);
            const scaledUrl = offscreenCanvas.toDataURL('image/jpeg', 0.85);
            performRecognition(scaledUrl, w, h);
          } else {
            performRecognition(rawDataUrl, w, h);
          }
        };
        img.src = rawDataUrl;
      };
      reader.readAsDataURL(file);
    });
  }

  // Snapshot Controls ([C9] Issue #34)
  if (snapshotBtn) {
    snapshotBtn.addEventListener('click', captureAnnotatedSnapshot);
  }

  if (autoSnapshotToggle) {
    const savedAuto = localStorage.getItem('ai_person_auto_snapshot') === 'true';
    autoSnapshotToggle.checked = savedAuto;
    autoSnapshotToggle.addEventListener('change', function () {
      localStorage.setItem('ai_person_auto_snapshot', autoSnapshotToggle.checked ? 'true' : 'false');
    });
  }

  // ---- Unknown Face Suggestions UI & Quick Enrollment ([C14] Issue #39) -------
  const unknownBanner = document.getElementById('unknown-suggestion-banner');
  const unknownDetail = document.getElementById('unknown-suggestion-detail');
  const unknownThumbWrap = document.getElementById('unknown-suggestion-thumb-wrap');
  const unknownQuickName = document.getElementById('unknown-quick-name');
  const unknownQuickEnrollBtn = document.getElementById('unknown-quick-enroll-btn');
  const unknownDismissBtn = document.getElementById('unknown-dismiss-btn');
  const unknownQuickConsent = document.getElementById('unknown-quick-consent');
  const unknownQuickConsentError = document.getElementById('unknown-quick-consent-error');

  function setUnknownConsentError(show) {
    if (unknownQuickConsentError) unknownQuickConsentError.hidden = !show;
    if (unknownQuickConsent) {
      if (show) unknownQuickConsent.setAttribute('aria-invalid', 'true');
      else unknownQuickConsent.removeAttribute('aria-invalid');
    }
  }

  if (unknownQuickConsent) {
    unknownQuickConsent.addEventListener('change', function () {
      if (unknownQuickConsent.checked) setUnknownConsentError(false);
    });
  }

  let activeUnknownClusterId = null;
  let lastCheckSuggestionTime = 0;

  async function checkUnknownSuggestions() {
    const now = Date.now();
    if (now - lastCheckSuggestionTime < 5000) return;
    lastCheckSuggestionTime = now;

    try {
      const resp = await fetch('/api/suggestions/unknown');
      if (!resp.ok) return;
      if (resp.status === 429) {
        // [D3] API Rate Limiting & DoS Protection
        const retryAfterHeader = resp.headers.get('Retry-After');
        const retrySec = retryAfterHeader ? parseInt(retryAfterHeader, 10) : 2;
        rateLimitBackoffMs = Math.min((retrySec || 2) * 1000, 10000);
        if (announcement) announcement.textContent = `AARVI is busy. Please wait ${retrySec} seconds, then try again.`;
        return;
      }

      const data = await resp.json();
      const suggestions = data.suggestions || [];
      if (suggestions.length > 0 && unknownBanner) {
        const top = suggestions[0];
        if (top.cluster_id !== activeUnknownClusterId && unknownQuickConsent) {
          // Consent belongs to one person: a different visitor starts unticked.
          unknownQuickConsent.checked = false;
          setUnknownConsentError(false);
        }
        activeUnknownClusterId = top.cluster_id;
        if (unknownDetail) {
          unknownDetail.textContent = `Seen ${top.sightings_count} times recently. Would you like to register this person?`;
        }
        if (unknownThumbWrap) {
          if (top.thumbnail) {
            unknownThumbWrap.innerHTML = `<img src="${top.thumbnail}" class="unknown-suggestion-thumb" alt="Unrecognized person" />`;
          } else {
            unknownThumbWrap.innerHTML = '<span class="unknown-suggestion-thumb-placeholder">&#128100;</span>';
          }
        }
        unknownBanner.hidden = false;
      } else if (unknownBanner) {
        unknownBanner.hidden = true;
      }
    } catch (e) {}
  }

  if (unknownQuickEnrollBtn && unknownQuickName) {
    unknownQuickEnrollBtn.addEventListener('click', async function () {
      const name = unknownQuickName.value.trim();
      if (!name || !activeUnknownClusterId) return;
      // The server refuses enrolment without consent ([H12] #162); say why here first.
      if (!unknownQuickConsent || !unknownQuickConsent.checked) {
        setUnknownConsentError(true);
        if (announcement) announcement.textContent = 'Confirm that this person has agreed to be registered.';
        if (unknownQuickConsent) unknownQuickConsent.focus();
        return;
      }
      setUnknownConsentError(false);

      unknownQuickEnrollBtn.disabled = true;
      unknownQuickEnrollBtn.textContent = 'Registering...';

      try {
        const resp = await AdminAuth.fetch(`/api/suggestions/unknown/${activeUnknownClusterId}/enroll`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ name: name, consent: true }),
        });
        if (resp.status === 429) {
        // [D3] API Rate Limiting & DoS Protection
        const retryAfterHeader = resp.headers.get('Retry-After');
        const retrySec = retryAfterHeader ? parseInt(retryAfterHeader, 10) : 2;
        rateLimitBackoffMs = Math.min((retrySec || 2) * 1000, 10000);
        if (announcement) announcement.textContent = `AARVI is busy. Please wait ${retrySec} seconds, then try again.`;
        return;
      }

      const data = await resp.json();

        if (resp.ok && data.status === 'ok') {
          if (unknownBanner) unknownBanner.hidden = true;
          unknownQuickName.value = '';
          if (unknownQuickConsent) unknownQuickConsent.checked = false;
          speakAnnouncement(`Successfully registered ${data.person.name}.`);
          if (window.AIAudioFeedback) {
            window.AIAudioFeedback.playMatch(data.person.id);
          }
        } else {
          alert(data.error && data.error.message ? data.error.message : 'Registration failed.');
        }
      } catch (err) {
        alert('Could not enroll person. Check network connection.');
      } finally {
        unknownQuickEnrollBtn.disabled = false;
        unknownQuickEnrollBtn.textContent = 'Register';
      }
    });
  }

  if (unknownDismissBtn) {
    unknownDismissBtn.addEventListener('click', async function () {
      if (!activeUnknownClusterId) {
        if (unknownBanner) unknownBanner.hidden = true;
        return;
      }
      try {
        await AdminAuth.fetch(`/api/suggestions/unknown/${activeUnknownClusterId}/dismiss`, { method: 'POST' });
      } catch (e) {}
      if (unknownBanner) unknownBanner.hidden = true;
      activeUnknownClusterId = null;
    });
  }

  // Initial check for any pending suggestions
  setTimeout(checkUnknownSuggestions, 1500);

  // Clean cancellation and resource teardown on page navigation or tab unload
  function teardownResources() {
    stopLiveRecognition();
    cancelSpeech();
  }
  window.addEventListener('pagehide', teardownResources);
  window.addEventListener('beforeunload', teardownResources);
})();
