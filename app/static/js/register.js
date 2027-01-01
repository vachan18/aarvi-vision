/**
 * register.js - Biometric Enrollment Studio frontend controller.
 * Multi-photo registration wizard supporting 1 to 4 guided angles (frontal,
 * slight left, slight right, smile), live webcam snapshot studio, drag-and-drop batch
 * assignment, and accessible real-time validation.
 * Strictly adheres to CSP (no inline scripts/handlers/styles).
 */
(function () {
  'use strict';

  // Form & Primary Input Elements
  const form = document.getElementById('register-form');
  const nameInput = document.getElementById('person-name');
  const consentCheckbox = document.getElementById('consent-checkbox');
  const dropzone = document.getElementById('upload-dropzone');
  const chosenFilename = document.getElementById('chosen-filename');
  const batchUploadInput = document.getElementById('batch-upload-input');

  // Coverage & Progress Elements
  const coverageBadge = document.getElementById('coverage-badge');
  const enrollmentProgress = document.getElementById('enrollment-progress');
  const enrollmentProgressFill = document.getElementById('enrollment-progress-fill');

  // Action Buttons & Live Announcements
  const submitBtn = document.getElementById('submit-btn');
  const submitBtnText = document.getElementById('submit-btn-text');
  const feedbackError = document.getElementById('feedback-error');
  const feedbackErrorText = document.getElementById('feedback-error-text');
  const feedbackSuccess = document.getElementById('feedback-success');
  const feedbackSuccessText = document.getElementById('feedback-success-text');
  const registerAnotherBtn = document.getElementById('register-another-btn');

  // Live Camera Studio Elements
  const cameraModal = document.getElementById('camera-studio-modal');
  const closeCameraModalBtn = document.getElementById('close-camera-modal');
  let studioTriggerElement = null;
  const cancelCameraBtn = document.getElementById('cancel-camera-btn');
  const snapPhotoBtn = document.getElementById('snap-photo-btn');
  const studioVideo = document.getElementById('studio-camera-video');
  const camActivePoseLabel = document.getElementById('cam-active-pose-label');
  const camPoseInstruction = document.getElementById('cam-pose-instruction');
  const cameraStudioError = document.getElementById('camera-studio-error');
  const cameraStudioErrorText = document.getElementById('camera-studio-error-text');

  let activeStudioSlotIndex = 0;
  let studioMediaStream = null;

  // 4 Guided Angle Slots Definition
  const SLOTS = [
    {
      index: 0,
      pose: 'frontal',
      label: 'Frontal (0°)',
      instruction: 'Look directly into the camera lens with a neutral expression.',
      required: true,
      cardEl: document.getElementById('slot-card-0'),
      inputEl: document.getElementById('person-image'),
      statusEl: document.getElementById('slot-status-0'),
      placeholderEl: document.getElementById('slot-placeholder-0'),
      imgEl: document.getElementById('slot-img-0'),
      file: null,
      dataUrl: null,
      previewUrl: null
    },
    {
      index: 1,
      pose: 'left',
      label: 'Slight Left (~15°)',
      instruction: 'Turn head slightly to the left (~15 degrees).',
      required: false,
      cardEl: document.getElementById('slot-card-1'),
      inputEl: document.getElementById('person-image-left'),
      statusEl: document.getElementById('slot-status-1'),
      placeholderEl: document.getElementById('slot-placeholder-1'),
      imgEl: document.getElementById('slot-img-1'),
      file: null,
      dataUrl: null,
      previewUrl: null
    },
    {
      index: 2,
      pose: 'right',
      label: 'Slight Right (~15°)',
      instruction: 'Turn head slightly to the right (~15 degrees).',
      required: false,
      cardEl: document.getElementById('slot-card-2'),
      inputEl: document.getElementById('person-image-right'),
      statusEl: document.getElementById('slot-status-2'),
      placeholderEl: document.getElementById('slot-placeholder-2'),
      imgEl: document.getElementById('slot-img-2'),
      file: null,
      dataUrl: null,
      previewUrl: null
    },
    {
      index: 3,
      pose: 'smile',
      label: 'Smile / Expression',
      instruction: 'Smile or show a natural facial expression.',
      required: false,
      cardEl: document.getElementById('slot-card-3'),
      inputEl: document.getElementById('person-image-smile'),
      statusEl: document.getElementById('slot-status-3'),
      placeholderEl: document.getElementById('slot-placeholder-3'),
      imgEl: document.getElementById('slot-img-3'),
      file: null,
      dataUrl: null,
      previewUrl: null
    }
  ];

  function clearFeedback() {
    if (feedbackError) {
      feedbackError.hidden = true;
      if (feedbackErrorText) feedbackErrorText.textContent = '';
    }
    if (feedbackSuccess) {
      feedbackSuccess.hidden = true;
    }
  }

  function showError(message) {
    if (feedbackSuccess) feedbackSuccess.hidden = true;
    if (feedbackError && feedbackErrorText) {
      feedbackErrorText.textContent = message;
      feedbackError.hidden = false;
      feedbackError.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function showSuccess(message) {
    if (feedbackError) feedbackError.hidden = true;
    if (feedbackSuccess && feedbackSuccessText) {
      feedbackSuccessText.textContent = message;
      feedbackSuccess.hidden = false;
      feedbackSuccess.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function getFilledSlots() {
    return SLOTS.filter(function (slot) {
      return Boolean(slot.file || slot.dataUrl);
    });
  }

  function updateCoverage() {
    const filled = getFilledSlots();
    const count = filled.length;

    if (coverageBadge) {
      coverageBadge.textContent = count + ' of 4 poses';
      coverageBadge.className = count >= 3 ? 'badge badge--success' : (count >= 1 ? 'badge badge--primary' : 'badge badge--neutral');
    }

    if (enrollmentProgress) {
      enrollmentProgress.setAttribute('aria-valuenow', count.toString());
    }

    if (enrollmentProgressFill) {
      enrollmentProgressFill.className = 'progress-bar-fill progress-bar-fill--' + count;
    }

    if (chosenFilename) {
      chosenFilename.textContent = count > 0 ? count + ' photo(s) selected' : 'No files selected';
    }
  }

  const stepNav1 = document.getElementById('step-nav-1');
  const stepNav2 = document.getElementById('step-nav-2');
  const stepStatus1 = document.getElementById('step-status-1');
  const stepStatus2 = document.getElementById('step-status-2');
  const step1Badge = document.getElementById('step-1-badge');
  const duplicateWarningBanner = document.getElementById('duplicate-warning-banner');
  const duplicateWarningText = document.getElementById('duplicate-warning-text');
  let duplicateCheckTimer = null;

  function updateSubmitState() {
    if (!submitBtn) return;
    const hasName = nameInput && nameInput.value.trim().length > 0;
    const hasConsent = consentCheckbox && consentCheckbox.checked;
    const filledCount = getFilledSlots().length;
    const hasAtLeastOnePhoto = filledCount > 0;
    const step1Valid = Boolean(hasName && hasConsent);

    if (stepNav1) {
      if (step1Valid) {
        stepNav1.classList.add('is-completed');
        if (stepStatus1) stepStatus1.textContent = 'Completed';
        if (step1Badge) {
          step1Badge.className = 'badge badge--success';
          step1Badge.textContent = 'Step 1 of 3: complete';
        }
      } else {
        stepNav1.classList.remove('is-completed');
        if (stepStatus1) stepStatus1.textContent = !hasName ? 'Enter full name' : 'Consent confirmation required';
        if (step1Badge) {
          step1Badge.className = 'badge badge--neutral';
          step1Badge.textContent = 'Step 1 of 3';
        }
      }
    }

    if (stepNav2) {
      if (hasAtLeastOnePhoto) {
        stepNav2.classList.add('is-active');
        if (filledCount >= 3) {
          stepNav2.classList.add('is-completed');
        } else {
          stepNav2.classList.remove('is-completed');
        }
        if (stepStatus2) stepStatus2.textContent = `${filledCount} pose(s) ready`;
      } else {
        stepNav2.classList.remove('is-completed');
        if (step1Valid) {
          stepNav2.classList.add('is-active');
        }
        if (stepStatus2) stepStatus2.textContent = '1 frontal required (up to 4 poses)';
      }
    }

    submitBtn.disabled = !(step1Valid && hasAtLeastOnePhoto);
  }

  function checkDuplicatePerson(name) {
    if (!duplicateWarningBanner || !duplicateWarningText) return;
    const trimmed = name.trim();
    if (trimmed.length < 2) {
      duplicateWarningBanner.hidden = true;
      duplicateWarningText.textContent = '';
      return;
    }

    fetch('/api/persons?q=' + encodeURIComponent(trimmed))
      .then(function (r) { return r.json(); })
      .then(function (data) {
        if (data.status === 'ok' && data.persons && data.persons.length > 0) {
          const match = data.persons.find(function (p) {
            return p.name.trim().toLowerCase() === trimmed.toLowerCase();
          });
          if (match) {
            duplicateWarningText.textContent = 'A person named "' + match.name + '" is already registered (ID #' + match.id + '). You may view their profile in Manage People or continue to register as a separate profile.';
            duplicateWarningBanner.hidden = false;
          } else {
            duplicateWarningBanner.hidden = true;
            duplicateWarningText.textContent = '';
          }
        } else {
          duplicateWarningBanner.hidden = true;
          duplicateWarningText.textContent = '';
        }
      })
      .catch(function () {});
  }

  function updateSlotUI(slot) {
    const hasPhoto = Boolean(slot.file || slot.dataUrl);
    const removeBtn = slot.cardEl ? slot.cardEl.querySelector('.slot-remove-trigger') : null;

    if (slot.cardEl) {
      if (hasPhoto) {
        slot.cardEl.classList.add('photo-slot-card--filled');
      } else {
        slot.cardEl.classList.remove('photo-slot-card--filled');
      }
    }

    if (slot.statusEl) {
      if (hasPhoto) {
        slot.statusEl.textContent = 'Ready';
        slot.statusEl.classList.add('slot-status-indicator--ready');
        slot.statusEl.setAttribute('aria-label', 'Status: Ready');
      } else {
        slot.statusEl.textContent = 'Empty';
        slot.statusEl.classList.remove('slot-status-indicator--ready');
        slot.statusEl.setAttribute('aria-label', 'Status: Empty');
      }
    }

    if (slot.placeholderEl) {
      slot.placeholderEl.hidden = hasPhoto;
    }

    if (slot.imgEl) {
      if (hasPhoto && slot.previewUrl) {
        slot.imgEl.src = slot.previewUrl;
        slot.imgEl.hidden = false;
      } else {
        slot.imgEl.src = '';
        slot.imgEl.hidden = true;
      }
    }

    if (removeBtn) {
      removeBtn.hidden = !hasPhoto;
    }

    updateCoverage();
    updateSubmitState();
  }

  // Previews use data: URLs, not blob: URLs: the CSP's img-src allows only
  // 'self' and data: (#168).
  function readFileAsDataUrl(file) {
    return new Promise(function (resolve, reject) {
      const reader = new FileReader();
      reader.onload = function () {
        if (typeof reader.result === 'string') resolve(reader.result);
        else reject(new Error('The photo could not be read.'));
      };
      reader.onerror = function () {
        reject(reader.error || new Error('The photo could not be read.'));
      };
      reader.readAsDataURL(file);
    });
  }

  // Several phone photos together pass the server's 10 MB request limit, so large ones are
  // shrunk first. Same numbers as frontend/src/features/people/shared/preparePhoto.ts.
  async function preparePhoto(file) {
    if (file.size <= 1024 * 1024) return file;
    const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' });
    try {
      const scale = Math.min(1, 1600 / Math.max(bitmap.width, bitmap.height));
      const canvas = document.createElement('canvas');
      canvas.width = Math.max(1, Math.round(bitmap.width * scale));
      canvas.height = Math.max(1, Math.round(bitmap.height * scale));
      canvas.getContext('2d').drawImage(bitmap, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise(function (resolve) { canvas.toBlob(resolve, 'image/jpeg', 0.9); });
      if (!blob) throw new Error('The photo could not be read.');
      return new File([blob], file.name.replace(/\.[^.]*$/, '') + '.jpg', { type: 'image/jpeg' });
    } finally {
      bitmap.close();
    }
  }

  function clearSlot(slot) {
    slot.pending = null;
    slot.file = null;
    slot.dataUrl = null;
    slot.previewUrl = null;
    if (slot.inputEl) {
      slot.inputEl.value = '';
    }
    updateSlotUI(slot);
  }

  function setSlotFile(slot, file) {
    clearFeedback();
    if (!file) {
      clearSlot(slot);
      return;
    }

    const validExtensions = ['image/jpeg', 'image/png', 'image/webp'];
    const lowerName = file.name.toLowerCase();
    const hasValidExt = lowerName.endsWith('.jpg') || lowerName.endsWith('.jpeg') || lowerName.endsWith('.png') || lowerName.endsWith('.webp');

    if (!hasValidExt && !validExtensions.includes(file.type)) {
      showError('Unsupported format for "' + file.name + '". Please upload JPEG, PNG, or WEBP.');
      clearSlot(slot);
      return;
    }

    const maxBytes = 25 * 1024 * 1024;
    if (file.size > maxBytes) {
      showError('"' + file.name + '" exceeds the maximum allowed size of 25 MB.');
      clearSlot(slot);
      return;
    }

    if (file.size === 0) {
      showError('"' + file.name + '" is empty (0 bytes).');
      clearSlot(slot);
      return;
    }

    slot.file = null;
    slot.dataUrl = null;
    slot.previewUrl = null;
    slot.pending = file;
    updateSlotUI(slot);

    preparePhoto(file).then(async function (photo) {
      const dataUrl = await readFileAsDataUrl(photo);
      // Ignore a stale read: the slot was cleared or given another photo meanwhile.
      if (slot.pending !== file) return;
      slot.pending = null;
      slot.file = photo;
      slot.previewUrl = dataUrl;
      updateSlotUI(slot);
    }).catch(function () {
      if (slot.pending !== file) return;
      clearSlot(slot);
      showError('"' + file.name + '" could not be read. Try another photo.');
    });
  }

  function setSlotDataUrl(slot, dataUrl) {
    clearFeedback();
    slot.pending = null;
    slot.file = null;
    slot.dataUrl = dataUrl;
    slot.previewUrl = dataUrl;
    updateSlotUI(slot);
  }

  // Bind per-slot file inputs and action triggers
  SLOTS.forEach(function (slot) {
    if (slot.inputEl) {
      slot.inputEl.addEventListener('change', function () {
        const file = slot.inputEl.files && slot.inputEl.files[0];
        setSlotFile(slot, file);
      });
    }

    if (slot.cardEl) {
      const removeBtn = slot.cardEl.querySelector('.slot-remove-trigger');
      if (removeBtn) {
        removeBtn.addEventListener('click', function () {
          clearSlot(slot);
        });
      }

      const camBtn = slot.cardEl.querySelector('.slot-cam-trigger');
      if (camBtn) {
        camBtn.addEventListener('click', function () {
          openCameraStudio(slot.index);
        });
      }
    }
  });

  // Batch Multi-File Upload & Drag-and-Drop Auto-Fill
  function assignFilesToSlots(files) {
    if (!files || files.length === 0) return;
    clearFeedback();

    let slotIdx = 0;
    for (let i = 0; i < files.length && slotIdx < SLOTS.length; i++) {
      const file = files[i];
      setSlotFile(SLOTS[slotIdx], file);
      slotIdx++;
    }

    updateSubmitState();
  }

  if (batchUploadInput) {
    batchUploadInput.addEventListener('change', function () {
      assignFilesToSlots(batchUploadInput.files);
    });
  }

  if (dropzone) {
    ['dragenter', 'dragover'].forEach(function (eventName) {
      dropzone.addEventListener(eventName, function (e) {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.add('is-dragover');
      });
    });

    ['dragleave', 'drop'].forEach(function (eventName) {
      dropzone.addEventListener(eventName, function (e) {
        e.preventDefault();
        e.stopPropagation();
        dropzone.classList.remove('is-dragover');
      });
    });

    dropzone.addEventListener('drop', function (e) {
      const dt = e.dataTransfer;
      if (!dt || !dt.files || dt.files.length === 0) return;
      assignFilesToSlots(dt.files);
    });
  }

  // Live Camera Studio Logic
  // Spoken Framing Guidance for Assisted Biometric Capture (Phase 4, Issue #69)
  const POSE_AUDIO_GUIDANCE = {
    0: 'Center face in frame. Look straight ahead.',
    1: 'Turn head slightly left, approximately 15 degrees.',
    2: 'Turn head slightly right, approximately 15 degrees.',
    3: 'Smile naturally for expression capture.'
  };

  function speakStudioGuidance(text) {
    if (!text || !('speechSynthesis' in window)) return;
    try {
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(text);
      utterance.rate = 1.0;
      utterance.pitch = 1.0;
      utterance.lang = 'en-US';
      window.speechSynthesis.speak(utterance);
    } catch (e) {}
  }
  function openCameraStudio(slotIndex) {
    activeStudioSlotIndex = slotIndex;
    const slot = SLOTS[slotIndex];

    if (camActivePoseLabel) {
      camActivePoseLabel.textContent = slot.label;
    }
    if (camPoseInstruction) {
      camPoseInstruction.textContent = slot.instruction;
    }
    if (cameraStudioError) {
      cameraStudioError.hidden = true;
    }

    if (cameraModal) {
      studioTriggerElement = document.activeElement;
      cameraModal.hidden = false;
      if (closeCameraModalBtn) closeCameraModalBtn.focus();
    }

    startStudioCamera();
    speakStudioGuidance(POSE_AUDIO_GUIDANCE[slotIndex] || slot.instruction);
  }

  function closeCameraStudio() {
    stopStudioCamera();
    if (cameraModal) {
      cameraModal.hidden = true;
      if (studioTriggerElement && typeof studioTriggerElement.focus === 'function') {
        studioTriggerElement.focus();
        studioTriggerElement = null;
      }
    }
  }

  async function startStudioCamera() {
    stopStudioCamera();
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      showStudioError('Camera access is not supported by your browser.');
      return;
    }

    try {
      studioMediaStream = await navigator.mediaDevices.getUserMedia({
        video: {
          width: { ideal: 640 },
          height: { ideal: 480 },
          facingMode: 'user'
        },
        audio: false
      });

      if (studioVideo) {
        studioVideo.srcObject = studioMediaStream;
        await studioVideo.play();
      }
    } catch (err) {
      showStudioError('Could not access webcam. Please check permissions and ensure no other application is using it.');
    }
  }

  function stopStudioCamera() {
    if (studioMediaStream) {
      studioMediaStream.getTracks().forEach(function (track) {
        track.stop();
      });
      studioMediaStream = null;
    }
    if (studioVideo) {
      studioVideo.srcObject = null;
    }
  }

  function showStudioError(msg) {
    if (cameraStudioError && cameraStudioErrorText) {
      cameraStudioErrorText.textContent = msg;
      cameraStudioError.hidden = false;
    }
  }

  if (snapPhotoBtn) {
    snapPhotoBtn.addEventListener('click', function () {
      if (!studioVideo || !studioVideo.videoWidth) {
        showStudioError('Camera stream is not ready yet. Please wait a moment.');
        return;
      }

      const canvas = document.createElement('canvas');
      canvas.width = studioVideo.videoWidth;
      canvas.height = studioVideo.videoHeight;
      const ctx = canvas.getContext('2d');
      ctx.drawImage(studioVideo, 0, 0, canvas.width, canvas.height);

      const dataUrl = canvas.toDataURL('image/jpeg', 0.88);
      const activeSlot = SLOTS[activeStudioSlotIndex];
      setSlotDataUrl(activeSlot, dataUrl);

      // Auto-advance to next empty slot if available
      const nextEmptySlot = SLOTS.find(function (s) {
        return !s.file && !s.dataUrl;
      });

      const filledCount = SLOTS.filter(function (s) { return s.file || s.dataUrl; }).length;

      if (nextEmptySlot) {
        activeStudioSlotIndex = nextEmptySlot.index;
        if (camActivePoseLabel) camActivePoseLabel.textContent = nextEmptySlot.label;
        if (camPoseInstruction) camPoseInstruction.textContent = nextEmptySlot.instruction;
        speakStudioGuidance('Pose captured. Progress: ' + filledCount + ' of 4 poses captured. Next: ' + (POSE_AUDIO_GUIDANCE[nextEmptySlot.index] || nextEmptySlot.instruction));
      } else {
        // All 4 slots filled! Close studio cleanly
        speakStudioGuidance('Pose captured. All 4 poses captured successfully.');
        closeCameraStudio();
      }
    });
  }

  if (closeCameraModalBtn) {
    closeCameraModalBtn.addEventListener('click', closeCameraStudio);
  }
  if (cancelCameraBtn) {
    cancelCameraBtn.addEventListener('click', closeCameraStudio);
  }

  // Keyboard accessibility: ESC closes modal, Tab traps focus, Space captures frame
  document.addEventListener('keydown', function (e) {
    if (cameraModal && !cameraModal.hidden) {
      if (e.key === 'Escape') {
        closeCameraStudio();
        return;
      }
      if (e.key === 'Tab') {
        const focusables = cameraModal.querySelectorAll(
          'button:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey) {
            if (document.activeElement === first) {
              last.focus();
              e.preventDefault();
            }
          } else {
            if (document.activeElement === last) {
              first.focus();
              e.preventDefault();
            }
          }
        }
        return;
      }
      if (e.code === 'Space' && document.activeElement !== closeCameraModalBtn && document.activeElement !== cancelCameraBtn) {
        e.preventDefault();
        if (snapPhotoBtn) snapPhotoBtn.click();
      }
    }
  });

  // Base64 Data URL to Blob helper
  function dataUrlToBlob(dataUrl) {
    const parts = dataUrl.split(',');
    const byteString = atob(parts[1]);
    const mimeString = parts[0].split(':')[1].split(';')[0];
    const ab = new ArrayBuffer(byteString.length);
    const ia = new Uint8Array(ab);
    for (let i = 0; i < byteString.length; i++) {
      ia[i] = byteString.charCodeAt(i);
    }
    return new Blob([ab], { type: mimeString });
  }

  // Input & Consent Listeners for Real-Time Validation
  if (nameInput) {
    nameInput.addEventListener('input', function () {
      updateSubmitState();
      clearTimeout(duplicateCheckTimer);
      duplicateCheckTimer = setTimeout(function () {
        checkDuplicatePerson(nameInput.value);
      }, 350);
    });
  }
  if (consentCheckbox) {
    consentCheckbox.addEventListener('change', updateSubmitState);
  }

  // Guest / Retention Toggle ([E3] Issue #55)
  const guestCheckbox = document.getElementById('guest-checkbox');
  const retentionContainer = document.getElementById('retention-days-container');
  if (guestCheckbox && retentionContainer) {
    guestCheckbox.addEventListener('change', function () {
      retentionContainer.hidden = !guestCheckbox.checked;
    });
  }

  // Register Another Button
  if (registerAnotherBtn) {
    registerAnotherBtn.addEventListener('click', function () {
      if (form) form.reset();
      if (retentionContainer) retentionContainer.hidden = true;
      SLOTS.forEach(clearSlot);
      clearFeedback();
      updateCoverage();
      updateSubmitState();
      if (nameInput) nameInput.focus();
    });
  }

  // Form Submit Handler
  if (form) {
    form.addEventListener('submit', async function (e) {
      e.preventDefault();
      clearFeedback();

      const name = nameInput ? nameInput.value.trim() : '';
      if (!name) {
        showError('Please enter the person\'s full name.');
        if (nameInput) nameInput.focus();
        return;
      }

      if (!consentCheckbox || !consentCheckbox.checked) {
        showError('Biometric consent is required before registering facial reference data.');
        if (consentCheckbox) consentCheckbox.focus();
        return;
      }

      const filledSlots = getFilledSlots();
      if (filledSlots.length === 0) {
        showError('Please provide at least one reference facial photo (frontal portrait required).');
        return;
      }

      const formData = new FormData();
      formData.append('name', name);
      formData.append('consent', 'true');

      if (guestCheckbox && guestCheckbox.checked) {
        formData.append('is_guest', 'true');
        const expiresInDaysInput = document.getElementById('expires-in-days');
        if (expiresInDaysInput && expiresInDaysInput.value) {
          formData.append('expires_in_days', expiresInDaysInput.value);
        }
      }

      filledSlots.forEach(function (slot, idx) {
        if (slot.file) {
          formData.append('images', slot.file);
        } else if (slot.dataUrl) {
          const blob = dataUrlToBlob(slot.dataUrl);
          formData.append('images', blob, slot.pose + '.jpg');
        }
        formData.append('pose_' + idx, slot.pose);
      });

      if (submitBtn) submitBtn.disabled = true;
      if (submitBtnText) submitBtnText.textContent = 'Enrolling...';

      try {
        const resp = await AdminAuth.fetch('/api/persons', {
          method: 'POST',
          body: formData
        });

        const data = await resp.json();

        if (resp.status === 201 && data.status === 'ok') {
          const count = data.person.images_count || filledSlots.length;
          const photoWord = count === 1 ? '1 photo' : count + ' photos';
          showSuccess(`"${data.person.name}" registered successfully with ${photoWord} in local directory!`);
          form.reset();
          SLOTS.forEach(clearSlot);
        } else {
          // Keep existing filled photos on error so user doesn't lose inputs!
          const errorMsg = data.error && data.error.message ? data.error.message : 'Registration failed.';
          showError(errorMsg);
        }
      } catch (err) {
        showError('Network error or server unavailable. Please try again.');
      } finally {
        if (submitBtnText) submitBtnText.textContent = 'Register Person';
        updateSubmitState();
      }
    });
  }

  // Cleanup camera streams on page unload or visibility teardown
  window.addEventListener('pagehide', stopStudioCamera);
  window.addEventListener('beforeunload', stopStudioCamera);

  // Initial validation and coverage update
  updateCoverage();
  updateSubmitState();
})();
