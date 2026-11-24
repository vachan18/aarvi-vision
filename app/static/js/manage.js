/**
 * manage.js - Directory management, search, edit, photo replace, and delete operations.
 * Strictly adheres to CSP: self-hosted, no inline handlers, full keyboard accessibility.
 */
(function () {
  'use strict';

  // State
  let persons = [];
  let activeModal = null;
  let lastFocusedElement = null;
  let searchDebounceTimer = null;

  // DOM elements
  const searchInput = document.getElementById('search-input');
  const clearSearchBtn = document.getElementById('clear-search-btn');
  const filterTypeSelect = document.getElementById('filter-type-select');
  const sortBySelect = document.getElementById('sort-by-select');
  const exportBackupBtn = document.getElementById('export-backup-btn');
  const peopleCount = document.getElementById('people-count');
  const loadingState = document.getElementById('loading-state');
  const emptyState = document.getElementById('empty-state');
  const noResultsState = document.getElementById('no-results-state');
  const noResultsText = document.getElementById('no-results-text');
  const resetSearchBtn = document.getElementById('reset-search-btn');
  const peopleGrid = document.getElementById('people-grid');

  // Summary Metrics Elements
  const metricTotalEnrolled = document.getElementById('metric-total-enrolled');
  const metricStandardProfiles = document.getElementById('metric-standard-profiles');
  const metricGuestProfiles = document.getElementById('metric-guest-profiles');

  const manageError = document.getElementById('manage-error');
  const manageErrorText = document.getElementById('manage-error-text');
  const manageSuccess = document.getElementById('manage-success');
  const manageSuccessText = document.getElementById('manage-success-text');

  // Modals
  const editModal = document.getElementById('edit-modal');
  const editForm = document.getElementById('edit-name-form');
  const editPersonId = document.getElementById('edit-person-id');
  const editPersonName = document.getElementById('edit-person-name');

  const replaceModal = document.getElementById('replace-photo-modal');
  const replaceForm = document.getElementById('replace-photo-form');
  const replacePersonId = document.getElementById('replace-person-id');
  const replacePersonNameDisplay = document.getElementById('replace-person-name-display');
  const replaceFileInput = document.getElementById('replace-image-file');
  const replaceFilename = document.getElementById('replace-filename');
  const replacePreviewContainer = document.getElementById('replace-preview-container');
  const replaceImagePreview = document.getElementById('replace-image-preview');
  const replacePreviewMeta = document.getElementById('replace-preview-meta');

  const deleteModal = document.getElementById('delete-modal');
  const deletePersonName = document.getElementById('delete-person-name');
  const confirmDeleteBtn = document.getElementById('confirm-delete-btn');
  let personIdToDelete = null;

  // The file whose preview is being shown, so a stale read is ignored.
  let replacePreviewFile = null;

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

  // Feedback banners
  function clearFeedback() {
    manageError.hidden = true;
    manageErrorText.textContent = '';
    manageSuccess.hidden = true;
    manageSuccessText.textContent = '';
  }

  function showError(msg) {
    manageSuccess.hidden = true;
    manageErrorText.textContent = msg;
    manageError.hidden = false;
    manageError.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    if (window.AIToast && typeof window.AIToast.error === 'function') {
      window.AIToast.error('Action Failed', msg);
    }
  }

  function showSuccess(msg) {
    manageError.hidden = true;
    manageSuccessText.textContent = msg;
    manageSuccess.hidden = false;
    manageSuccess.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    if (window.AIToast && typeof window.AIToast.success === 'function') {
      window.AIToast.success('Success', msg);
    }
  }

  function formatDate(isoString) {
    if (!isoString) return 'Unknown';
    try {
      const d = new Date(isoString);
      return d.toLocaleDateString(undefined, {
        year: 'numeric',
        month: 'short',
        day: 'numeric',
      });
    } catch {
      return isoString;
    }
  }

  // Accessible Modal helpers with animated transitions ([B8] Issue #21)
  function openModal(modalElement, focusTarget) {
    lastFocusedElement = document.activeElement;
    if (window.openAnimatedModal) {
      window.openAnimatedModal(modalElement, focusTarget);
    } else {
      modalElement.hidden = false;
      modalElement.classList.add('is-open');
      if (focusTarget) {
        focusTarget.focus();
      } else {
        const focusable = modalElement.querySelector('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])');
        if (focusable) focusable.focus();
      }
    }
    activeModal = modalElement;
    document.body.style.overflow = 'hidden';
  }

  function closeModal() {
    if (!activeModal) return;
    const modalToClose = activeModal;
    activeModal = null;
    document.body.style.overflow = '';

    if (window.closeAnimatedModal) {
      window.closeAnimatedModal(modalToClose, function () {
        if (lastFocusedElement && typeof lastFocusedElement.focus === 'function') {
          lastFocusedElement.focus();
        }
      });
    } else {
      modalToClose.hidden = true;
      modalToClose.classList.remove('is-open');
      if (lastFocusedElement && typeof lastFocusedElement.focus === 'function') {
        lastFocusedElement.focus();
      }
    }
  }

  // Trap focus & Escape key inside modal
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape' && activeModal) {
      closeModal();
      return;
    }

    if (e.key === 'Tab' && activeModal) {
      const focusables = activeModal.querySelectorAll(
        'button:not([disabled]), [href], input:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
      );
      if (focusables.length === 0) return;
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
  });

  // Modal close buttons
  document.querySelectorAll('[data-close-modal]').forEach(function (btn) {
    btn.addEventListener('click', closeModal);
  });

  // Fetch people list
  async function loadPeople(query = '') {
    loadingState.hidden = false;
    emptyState.hidden = true;
    noResultsState.hidden = true;
    peopleGrid.hidden = true;

    try {
      const url = query ? `/api/persons?q=${encodeURIComponent(query)}` : '/api/persons';
      const resp = await fetch(url);
      const data = await resp.json();

      loadingState.hidden = true;

      if (data.status !== 'ok') {
        showError(data.error && data.error.message ? data.error.message : 'Failed to load people.');
        return;
      }

      persons = data.persons || [];
      renderDirectory(query);
    } catch (err) {
      loadingState.hidden = true;
      showError('Could not connect to the local server.');
    }
  }

  function getFilteredPersons() {
    const filterType = filterTypeSelect ? filterTypeSelect.value : 'all';
    let filtered = persons.filter(function (person) {
      if (filterType === 'standard' && person.is_guest) return false;
      if (filterType === 'guest' && !person.is_guest) return false;
      return true;
    });

    const sortBy = sortBySelect ? sortBySelect.value : 'name-asc';
    filtered.sort(function (a, b) {
      if (sortBy === 'name-desc') {
        return (b.name || '').localeCompare(a.name || '');
      } else if (sortBy === 'newest') {
        return new Date(b.created_at || 0) - new Date(a.created_at || 0);
      } else if (sortBy === 'oldest') {
        return new Date(a.created_at || 0) - new Date(b.created_at || 0);
      }
      return (a.name || '').localeCompare(b.name || '');
    });

    return filtered;
  }

  function renderDirectory(query = '') {
    const filtered = getFilteredPersons();
    const count = filtered.length;
    const totalCount = persons.length;

    // Update compact summary metrics
    if (metricTotalEnrolled) metricTotalEnrolled.textContent = totalCount;
    if (metricStandardProfiles) metricStandardProfiles.textContent = persons.filter(p => !p.is_guest).length;
    if (metricGuestProfiles) metricGuestProfiles.textContent = persons.filter(p => p.is_guest).length;

    if (query || (filterTypeSelect && filterTypeSelect.value !== 'all')) {
      clearSearchBtn.hidden = !query;
      peopleCount.textContent = `Showing ${count} of ${totalCount} ${totalCount === 1 ? 'person' : 'people'}`;
    } else {
      clearSearchBtn.hidden = true;
      peopleCount.textContent = `${totalCount} ${totalCount === 1 ? 'person' : 'people'} registered`;
    }

    if (count === 0) {
      peopleGrid.hidden = true;
      if (query || (filterTypeSelect && filterTypeSelect.value !== 'all')) {
        noResultsText.textContent = query ? `No people match "${query}".` : 'No registered people match the selected profile filter.';
        noResultsState.hidden = false;
      } else {
        emptyState.hidden = false;
      }
      return;
    }

    noResultsState.hidden = true;
    emptyState.hidden = true;
    peopleGrid.innerHTML = '';
    peopleGrid.hidden = false;

    filtered.forEach(function (person, idx) {
      const card = createPersonCard(person);
      card.style.setProperty('--card-index', idx);
      card.classList.add('card-entrance');
      peopleGrid.appendChild(card);
    });
  }

  function createAvatarFallback(name) {
    const fallback = document.createElement('div');
    fallback.className = 'person-card__fallback';
    fallback.setAttribute('aria-label', `Portrait photo unavailable for ${name}`);
    
    const initial = (name || '?').trim().charAt(0).toUpperCase();
    fallback.innerHTML = `
      <div class="fallback-avatar-wrapper">
        <svg class="fallback-avatar-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">
          <circle cx="12" cy="8" r="4" fill="none" stroke="currentColor" stroke-width="1.8"/>
          <path d="M4 20c0-4.4 3.6-8 8-8s8 3.6 8 8" fill="none" stroke="currentColor" stroke-width="1.8"/>
        </svg>
        <span class="fallback-avatar-initial">${initial}</span>
      </div>
    `;
    return fallback;
  }

  function createPersonCard(person) {
    const card = document.createElement('article');
    card.className = 'card person-card person-card--dossier';
    card.id = `person-card-${person.id}`;
    card.setAttribute('aria-labelledby', `person-name-${person.id}`);

    // Dignified Dossier Header with 64x64 Avatar & Details (Section 4.3)
    const dossierTop = document.createElement('div');
    dossierTop.className = 'person-card__dossier-top';

    const media = document.createElement('div');
    media.className = 'person-card__media person-card__avatar-frame';

    if (person.has_image && person.image_url) {
      const img = document.createElement('img');
      img.id = `person-img-${person.id}`;
      img.className = 'person-card__img person-card__avatar';
      img.src = `${person.image_url}?t=${encodeURIComponent(person.updated_at || Date.now())}`;
      img.alt = `Facial portrait of ${person.name}`;
      img.loading = 'lazy';
      img.addEventListener('error', function () {
        media.innerHTML = '';
        media.appendChild(createAvatarFallback(person.name));
      });
      media.appendChild(img);
    } else {
      media.appendChild(createAvatarFallback(person.name));
    }
    dossierTop.appendChild(media);

    const dossierHeaderInfo = document.createElement('div');
    dossierHeaderInfo.className = 'person-card__header-info';

    const header = document.createElement('div');
    header.className = 'person-card__header';

    const title = document.createElement('h3');
    title.id = `person-name-${person.id}`;
    title.className = 'person-card__title';
    title.textContent = person.name;
    header.appendChild(title);

    if (person.has_embedding) {
      const badge = document.createElement('span');
      badge.className = 'person-card__badge badge badge--success';
      badge.innerHTML = `<span class="status-dot status-dot--live" aria-hidden="true"></span>Active`;
      header.appendChild(badge);
    }
    dossierHeaderInfo.appendChild(header);

    const enrolledMeta = document.createElement('div');
    enrolledMeta.className = 'person-card__enrolled-date text-muted';
    enrolledMeta.textContent = `Enrolled: ${formatDate(person.created_at)}`;
    dossierHeaderInfo.appendChild(enrolledMeta);

    dossierTop.appendChild(dossierHeaderInfo);
    card.appendChild(dossierTop);

    const body = document.createElement('div');
    body.className = 'person-card__body';

    // Multi-Pose Indicators & Coverage Count
    const count = person.images_count || (person.has_image ? 1 : 0);
    const meta = document.createElement('div');
    meta.className = 'person-card__meta';

    const photosItem = document.createElement('div');
    photosItem.className = 'person-card__meta-item';
    photosItem.innerHTML = `
      <span class="person-card__meta-label">Photos:</span>
      <span class="person-card__meta-value">${count} reference ${count === 1 ? 'angle' : 'angles'}</span>
    `;
    meta.appendChild(photosItem);

    if (person.updated_at && person.updated_at !== person.created_at) {
      const upItem = document.createElement('div');
      upItem.className = 'person-card__meta-item';
      upItem.innerHTML = `
        <span class="person-card__meta-label">Updated:</span>
        <span class="person-card__meta-value">${formatDate(person.updated_at)}</span>
      `;
      meta.appendChild(upItem);
    }
    body.appendChild(meta);

    // Spoken Name Quote Preview
    const spokenQuote = document.createElement('div');
    spokenQuote.className = 'person-card__spoken-quote';
    spokenQuote.textContent = `“Spoken name: ${person.name}”`;
    body.appendChild(spokenQuote);

    // Quick Action Bar
    const actions = document.createElement('div');
    actions.className = 'person-card__actions';

    // 1. Test Audio Pronunciation Button
    const testAudioBtn = document.createElement('button');
    testAudioBtn.type = 'button';
    testAudioBtn.className = 'btn btn--small btn--ghost test-audio-btn';
    testAudioBtn.setAttribute('aria-label', `Test audio pronunciation for ${person.name}`);
    testAudioBtn.innerHTML = `&#128266; Test Audio`;
    testAudioBtn.addEventListener('click', function () {
      if ('speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel();
          const utterance = new SpeechSynthesisUtterance(person.name);
          utterance.rate = 1.0;
          utterance.pitch = 1.0;
          utterance.lang = 'en-US';
          window.speechSynthesis.speak(utterance);
        } catch (e) {}
      }
    });

    // 2. Edit Name Button
    const editBtn = document.createElement('button');
    editBtn.type = 'button';
    editBtn.className = 'btn btn--small btn--ghost';
    editBtn.textContent = 'Edit Name';
    editBtn.setAttribute('aria-label', `Edit name for ${person.name}`);
    editBtn.addEventListener('click', function () {
      editPersonId.value = person.id;
      editPersonName.value = person.name;
      openModal(editModal, editPersonName);
    });

    // 3. Change Photo Button
    const photoBtn = document.createElement('button');
    photoBtn.type = 'button';
    photoBtn.className = 'btn btn--small btn--ghost';
    photoBtn.textContent = 'Change Photo';
    photoBtn.setAttribute('aria-label', `Change reference photo for ${person.name}`);
    photoBtn.addEventListener('click', function () {
      replacePersonId.value = person.id;
      replacePersonNameDisplay.textContent = `Target profile: ${person.name}`;
      resetReplaceFileInput();
      openModal(replaceModal, replaceFileInput);
    });

    // 4. Dossier Profile Link
    const dossierLink = document.createElement('a');
    dossierLink.href = `/person/${person.id}`;
    dossierLink.className = 'btn btn--small btn--ghost';
    dossierLink.textContent = 'Dossier';
    dossierLink.setAttribute('aria-label', `View full dossier for ${person.name}`);

    // 5. Delete Profile Button
    const delBtn = document.createElement('button');
    delBtn.type = 'button';
    delBtn.className = 'btn btn--small btn--danger';
    delBtn.textContent = 'Delete';
    delBtn.setAttribute('aria-label', `Delete ${person.name}`);
    delBtn.addEventListener('click', function () {
      personIdToDelete = person.id;
      deletePersonName.textContent = person.name;
      const cancelBtn = document.getElementById('cancel-delete-btn');
      openModal(deleteModal, cancelBtn || confirmDeleteBtn);
    });

    actions.appendChild(testAudioBtn);
    actions.appendChild(editBtn);
    actions.appendChild(photoBtn);
    actions.appendChild(dossierLink);
    actions.appendChild(delBtn);

    body.appendChild(actions);
    card.appendChild(body);
    return card;
  }

  // Filter Type Handling
  if (filterTypeSelect) {
    filterTypeSelect.addEventListener('change', function () {
      renderDirectory(searchInput ? searchInput.value.trim() : '');
    });
  }

  // Sort Order Handling
  if (sortBySelect) {
    sortBySelect.addEventListener('change', function () {
      renderDirectory(searchInput ? searchInput.value.trim() : '');
    });
  }

  // Backup Export Feedback
  if (exportBackupBtn) {
    exportBackupBtn.addEventListener('click', function () {
      showSuccess('Generating full database backup archive (.zip)... Download started.');
    });
  }

  // Search Handling
  searchInput.addEventListener('input', function () {
    clearTimeout(searchDebounceTimer);
    const q = searchInput.value.trim();
    searchDebounceTimer = setTimeout(function () {
      loadPeople(q);
    }, 250);
  });

  searchInput.addEventListener('keydown', function (e) {
    if (e.key === 'Enter') {
      e.preventDefault();
      clearTimeout(searchDebounceTimer);
      loadPeople(searchInput.value.trim());
    }
  });

  clearSearchBtn.addEventListener('click', function () {
    searchInput.value = '';
    clearSearchBtn.hidden = true;
    searchInput.focus();
    loadPeople('');
  });

  resetSearchBtn.addEventListener('click', function () {
    searchInput.value = '';
    clearSearchBtn.hidden = true;
    if (filterTypeSelect) filterTypeSelect.value = 'all';
    searchInput.focus();
    loadPeople('');
  });

  // Edit Name Submit
  editForm.addEventListener('submit', async function (e) {
    e.preventDefault();
    const id = editPersonId.value;
    const name = editPersonName.value.trim();

    if (!name) {
      showError('Please enter a valid person name.');
      editPersonName.focus();
      return;
    }

    const saveNameBtn = document.getElementById('save-name-btn');
    saveNameBtn.disabled = true;
    saveNameBtn.textContent = 'Saving...';

    try {
      const resp = await AdminAuth.fetch(`/api/persons/${id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name }),
      });
      const data = await resp.json();

      if (resp.status === 200 && data.status === 'ok') {
        closeModal();
        showSuccess(`Updated profile name to "${data.person.name}".`);
        loadPeople(searchInput.value.trim());
      } else {
        const msg = data.error && data.error.message ? data.error.message : 'Failed to update name.';
        showError(msg);
      }
    } catch {
      showError('Network error. Could not update name.');
    } finally {
      saveNameBtn.disabled = false;
      saveNameBtn.textContent = 'Save Changes';
    }
  });

  // Replace Photo Handlers
  function resetReplaceFileInput() {
    replacePreviewFile = null;
    replaceFileInput.value = '';
    replaceFilename.textContent = 'No file selected';
    replaceImagePreview.src = '';
    replacePreviewMeta.textContent = '';
    replacePreviewContainer.hidden = true;
  }

  replaceFileInput.addEventListener('change', function () {
    const file = replaceFileInput.files && replaceFileInput.files[0];
    if (!file) {
      resetReplaceFileInput();
      return;
    }

    if (file.size > 5 * 1024 * 1024) {
      showError('File size exceeds the 5 MB limit.');
      resetReplaceFileInput();
      return;
    }

    replaceFilename.textContent = file.name;
    replacePreviewMeta.textContent = `Size: ${(file.size / 1024).toFixed(1)} KB`;

    replacePreviewFile = file;
    replaceImagePreview.src = '';
    replacePreviewContainer.hidden = true;
    readFileAsDataUrl(file).then(function (dataUrl) {
      if (replacePreviewFile !== file) return;
      replaceImagePreview.src = dataUrl;
      replacePreviewContainer.hidden = false;
    }).catch(function () {
      // The file can still be uploaded; only the preview is unavailable.
    });
  });

  replaceForm.addEventListener('submit', async function (e) {
    e.preventDefault();
    const id = replacePersonId.value;
    const file = replaceFileInput.files && replaceFileInput.files[0];

    if (!file) {
      showError('Please choose an image file first.');
      replaceFileInput.focus();
      return;
    }

    const formData = new FormData();
    formData.append('image', file);

    const submitBtn = document.getElementById('save-photo-btn');
    submitBtn.disabled = true;
    submitBtn.textContent = 'Uploading...';

    try {
      const resp = await AdminAuth.fetch(`/api/persons/${id}/image`, {
        method: 'POST',
        body: formData,
      });
      const data = await resp.json();

      if (resp.status === 200 && data.status === 'ok') {
        closeModal();
        showSuccess(`Facial photo for "${data.person.name}" was updated successfully.`);
        loadPeople(searchInput.value.trim());
      } else {
        const msg = data.error && data.error.message ? data.error.message : 'Photo upload failed.';
        showError(msg);
      }
    } catch {
      showError('Network error. Could not replace photo.');
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Update Photo';
    }
  });

  // Delete Confirm
  confirmDeleteBtn.addEventListener('click', async function () {
    if (!personIdToDelete) return;

    confirmDeleteBtn.disabled = true;
    confirmDeleteBtn.textContent = 'Deleting...';

    try {
      const resp = await AdminAuth.fetch(`/api/persons/${personIdToDelete}`, {
        method: 'DELETE',
      });
      const data = await resp.json();

      if (resp.status === 200 && data.status === 'ok') {
        closeModal();
        showSuccess('Person profile, biometric embeddings, and reference photos deleted.');
        loadPeople(searchInput.value.trim());
      } else {
        const msg = data.error && data.error.message ? data.error.message : 'Deletion failed.';
        showError(msg);
      }
    } catch {
      showError('Network error. Could not delete person.');
    } finally {
      confirmDeleteBtn.disabled = false;
      confirmDeleteBtn.textContent = 'Delete Permanently';
      personIdToDelete = null;
    }
  });

  // Restore Backup Modal Handlers ([C4] Issue #29)
  const openRestoreBtn = document.getElementById('open-restore-modal-btn');
  const closeRestoreBtn = document.getElementById('close-restore-modal-btn');
  const cancelRestoreBtn = document.getElementById('cancel-restore-btn');
  const restoreModal = document.getElementById('restore-modal');
  const restoreForm = document.getElementById('restore-backup-form');
  const backupFileInput = document.getElementById('backup-file-input');
  const submitRestoreBtn = document.getElementById('submit-restore-btn');
  const restoreError = document.getElementById('restore-error');
  const restoreErrorText = document.getElementById('restore-error-text');

  if (openRestoreBtn && restoreModal) {
    openRestoreBtn.addEventListener('click', function () {
      if (restoreError) restoreError.hidden = true;
      if (restoreForm) restoreForm.reset();
      if (submitRestoreBtn) submitRestoreBtn.disabled = true;
      openModal(restoreModal, backupFileInput);
    });
  }

  if (closeRestoreBtn) {
    closeRestoreBtn.addEventListener('click', closeModal);
  }
  if (cancelRestoreBtn) {
    cancelRestoreBtn.addEventListener('click', closeModal);
  }

  if (backupFileInput && submitRestoreBtn) {
    backupFileInput.addEventListener('change', function () {
      submitRestoreBtn.disabled = !(backupFileInput.files && backupFileInput.files.length > 0);
    });
  }

  if (restoreForm) {
    restoreForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      if (restoreError) restoreError.hidden = true;

      const file = backupFileInput && backupFileInput.files ? backupFileInput.files[0] : null;
      if (!file) {
        if (restoreError && restoreErrorText) {
          restoreErrorText.textContent = 'Please choose a backup ZIP file.';
          restoreError.hidden = false;
        }
        return;
      }

      const formData = new FormData();
      formData.append('backup', file);

      if (submitRestoreBtn) {
        submitRestoreBtn.disabled = true;
        submitRestoreBtn.textContent = 'Restoring...';
      }

      try {
        const resp = await AdminAuth.fetch('/api/database/import', {
          method: 'POST',
          body: formData,
        });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          closeModal();
          showSuccess(`Backup restored successfully (${data.persons_restored} people, ${data.images_restored} images).`);
          loadPeople();
        } else {
          const msg = data.error && data.error.message ? data.error.message : 'Restore failed.';
          if (restoreError && restoreErrorText) {
            restoreErrorText.textContent = msg;
            restoreError.hidden = false;
          }
        }
      } catch {
        if (restoreError && restoreErrorText) {
          restoreErrorText.textContent = 'Network error or server unavailable during restore.';
          restoreError.hidden = false;
        }
      } finally {
        if (submitRestoreBtn) {
          submitRestoreBtn.disabled = false;
          submitRestoreBtn.textContent = 'Start Restore';
        }
      }
    });
  }

  // ---- 5. Batch Identity Registration ([C13] Issue #38) ----------------------
  const openBatchBtn = document.getElementById('open-batch-modal-btn');
  const closeBatchBtn = document.getElementById('close-batch-modal-btn');
  const cancelBatchBtn = document.getElementById('cancel-batch-btn');
  const batchModal = document.getElementById('batch-modal');
  const batchForm = document.getElementById('batch-form');
  const batchFileInput = document.getElementById('batch-file-input');
  const batchDropZone = document.getElementById('batch-drop-zone');
  const batchFileLabel = document.getElementById('batch-file-label');
  const startBatchBtn = document.getElementById('start-batch-btn');
  const batchError = document.getElementById('batch-error');
  const batchProgress = document.getElementById('batch-progress');
  const batchResults = document.getElementById('batch-results');
  const batchConsent = document.getElementById('batch-consent-checkbox');

  if (openBatchBtn && batchModal) {
    openBatchBtn.addEventListener('click', function () {
      if (batchError) batchError.hidden = true;
      if (batchProgress) batchProgress.hidden = true;
      if (batchResults) {
        batchResults.hidden = true;
        batchResults.innerHTML = '';
      }
      if (batchForm) batchForm.reset();
      if (batchFileLabel) batchFileLabel.textContent = 'Select or drop a ZIP archive here';
      if (startBatchBtn) startBatchBtn.disabled = true;
      openModal(batchModal, batchFileInput);
    });
  }

  if (closeBatchBtn) closeBatchBtn.addEventListener('click', closeModal);
  if (cancelBatchBtn) cancelBatchBtn.addEventListener('click', closeModal);

  if (batchDropZone && batchFileInput) {
    batchDropZone.addEventListener('click', function () {
      batchFileInput.click();
    });

    batchDropZone.addEventListener('dragover', function (e) {
      e.preventDefault();
      batchDropZone.classList.add('batch-upload-zone--active');
    });

    batchDropZone.addEventListener('dragleave', function () {
      batchDropZone.classList.remove('batch-upload-zone--active');
    });

    batchDropZone.addEventListener('drop', function (e) {
      e.preventDefault();
      batchDropZone.classList.remove('batch-upload-zone--active');
      if (e.dataTransfer.files && e.dataTransfer.files.length > 0) {
        batchFileInput.files = e.dataTransfer.files;
        handleBatchFileSelect();
      }
    });

    batchFileInput.addEventListener('change', handleBatchFileSelect);
  }

  function handleBatchFileSelect() {
    const file = batchFileInput && batchFileInput.files ? batchFileInput.files[0] : null;
    if (file) {
      if (batchFileLabel) batchFileLabel.textContent = `Selected: ${file.name} (${(file.size / 1024 / 1024).toFixed(2)} MB)`;
      if (startBatchBtn) startBatchBtn.disabled = false;
      if (batchError) batchError.hidden = true;
    } else {
      if (batchFileLabel) batchFileLabel.textContent = 'Select or drop a ZIP archive here';
      if (startBatchBtn) startBatchBtn.disabled = true;
    }
  }

  if (batchForm) {
    batchForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      const file = batchFileInput && batchFileInput.files ? batchFileInput.files[0] : null;
      if (!file) return;
      // Batch enrolment stores biometric data too, so it needs consent ([N1] #116).
      if (batchConsent && !batchConsent.checked) {
        if (batchError) {
          batchError.textContent = 'Confirm that everyone in the archive has consented before registering them.';
          batchError.hidden = false;
        }
        batchConsent.focus();
        return;
      }

      if (batchError) batchError.hidden = true;
      if (batchProgress) batchProgress.hidden = false;
      if (startBatchBtn) {
        startBatchBtn.disabled = true;
        startBatchBtn.textContent = 'Processing...';
      }

      const formData = new FormData();
      formData.append('batch', file);
      formData.append('consent', 'true');

      try {
        const resp = await AdminAuth.fetch('/api/people/batch', {
          method: 'POST',
          body: formData,
        });
        const data = await resp.json();

        if (batchProgress) batchProgress.hidden = true;

        if (resp.ok && data.status === 'success') {
          const s = data.summary;
          if (batchResults) {
            batchResults.hidden = false;
            let resultsHtml = `
              <div class="batch-summary-stats">
                <div class="batch-stat-badge">
                  <span class="batch-stat-val">${s.persons_created}</span>
                  <span class="batch-stat-lbl">New People</span>
                </div>
                <div class="batch-stat-badge">
                  <span class="batch-stat-val">${s.images_enrolled}</span>
                  <span class="batch-stat-lbl">Photos Added</span>
                </div>
                <div class="batch-stat-badge">
                  <span class="batch-stat-val">${s.skipped_files}</span>
                  <span class="batch-stat-lbl">Skipped</span>
                </div>
              </div>
              <div class="batch-items-list">
            `;
            (data.results || []).forEach(function (r) {
              resultsHtml += `
                <div class="batch-item-row">
                  <strong>${r.person}</strong>
                  <span class="badge ${r.action === 'created' ? 'badge--ready' : 'badge--pill'}">${r.images_enrolled} enrolled</span>
                </div>
              `;
            });
            resultsHtml += `</div>`;
            batchResults.innerHTML = resultsHtml;
          }
          showSuccess(`Batch registration complete: ${s.persons_created} new profiles registered.`);
          loadPeople();
        } else {
          const errMsg = data.error && data.error.message ? data.error.message : (data.message || 'Batch registration failed.');
          if (batchError) {
            batchError.textContent = errMsg;
            batchError.hidden = false;
          }
        }
      } catch {
        if (batchProgress) batchProgress.hidden = true;
        if (batchError) {
          batchError.textContent = 'Network or server error during batch registration.';
          batchError.hidden = false;
        }
      } finally {
        if (startBatchBtn) {
          startBatchBtn.disabled = false;
          startBatchBtn.textContent = 'Process Batch';
        }
      }
    });
  }

  // Live updates from other tabs or devices (events.js, #84). Debounced so a
  // burst of events (e.g. a batch enrolment) causes one reload.
  let liveRefreshTimer = null;
  function scheduleLiveRefresh() {
    clearTimeout(liveRefreshTimer);
    liveRefreshTimer = setTimeout(function () {
      loadPeople(searchInput ? searchInput.value.trim() : '');
    }, 500);
  }
  window.addEventListener('sse:person_created', scheduleLiveRefresh);
  window.addEventListener('sse:database_updated', scheduleLiveRefresh);

  // Initial load
  loadPeople();
})();
