/**
 * person_detail.js - Individual person profile dossier controller ([C8] Issue #33).
 * Handles name editing, photo deletion, and profile removal.
 * Strictly adheres to CSP: no inline handlers or scripts.
 */
(function () {
  'use strict';

  const editBtn = document.getElementById('edit-profile-btn');
  const deleteBtn = document.getElementById('delete-profile-btn');
  const editModal = document.getElementById('edit-profile-modal');
  const deleteModal = document.getElementById('delete-profile-modal');
  const editForm = document.getElementById('edit-profile-form');
  const editNameInput = document.getElementById('edit-profile-name-input');
  const editError = document.getElementById('edit-profile-error');
  const editErrorText = document.getElementById('edit-profile-error-text');
  const saveProfileBtn = document.getElementById('save-profile-btn');
  const confirmDeleteBtn = document.getElementById('confirm-delete-profile-btn');
  const closeEditBtn = document.getElementById('close-edit-profile-modal');
  const cancelEditBtn = document.getElementById('cancel-edit-profile-btn');
  const closeDeleteBtn = document.getElementById('close-delete-profile-modal');
  const cancelDeleteBtn = document.getElementById('cancel-delete-profile-btn');
  const profileNameDisplay = document.getElementById('person-profile-name');
  const testPronounceBtn = document.getElementById('test-pronounce-btn');

  if (testPronounceBtn) {
    testPronounceBtn.addEventListener('click', function () {
      const name = profileNameDisplay ? profileNameDisplay.textContent.trim() : '';
      if (name && 'speechSynthesis' in window) {
        try {
          window.speechSynthesis.cancel();
          const utterance = new SpeechSynthesisUtterance(name);
          utterance.rate = 1.0;
          utterance.pitch = 1.0;
          utterance.lang = 'en-US';
          window.speechSynthesis.speak(utterance);
        } catch (e) {}
      }
    });
  }

  const feedbackRegion = document.getElementById('profile-feedback');
  const profileError = document.getElementById('profile-error');
  const profileErrorText = document.getElementById('profile-error-text');
  const profileSuccess = document.getElementById('profile-success');
  const profileSuccessText = document.getElementById('profile-success-text');

  const personId = editBtn ? editBtn.getAttribute('data-person-id') : null;

  function clearFeedback() {
    if (profileError) profileError.hidden = true;
    if (profileSuccess) profileSuccess.hidden = true;
  }

  function showError(msg) {
    clearFeedback();
    if (profileError && profileErrorText) {
      profileErrorText.textContent = msg;
      profileError.hidden = false;
      profileError.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function showSuccess(msg) {
    clearFeedback();
    if (profileSuccess && profileSuccessText) {
      profileSuccessText.textContent = msg;
      profileSuccess.hidden = false;
      profileSuccess.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function openModal(modal, focusEl) {
    if (!modal) return;
    modal.hidden = false;
    modal.classList.remove('modal-overlay--closing');
    if (focusEl) focusEl.focus();
  }

  function closeModal(modal) {
    if (!modal || modal.hidden) return;
    modal.classList.add('modal-overlay--closing');
    setTimeout(function () {
      modal.hidden = true;
      modal.classList.remove('modal-overlay--closing');
    }, 200);
  }

  // Edit Name
  if (editBtn && editModal) {
    editBtn.addEventListener('click', function () {
      if (editError) editError.hidden = true;
      openModal(editModal, editNameInput);
    });
  }

  if (closeEditBtn) closeEditBtn.addEventListener('click', function () { closeModal(editModal); });
  if (cancelEditBtn) cancelEditBtn.addEventListener('click', function () { closeModal(editModal); });

  if (editForm) {
    editForm.addEventListener('submit', async function (e) {
      e.preventDefault();
      if (!personId) return;

      const newName = editNameInput ? editNameInput.value.trim() : '';
      if (!newName) {
        if (editError && editErrorText) {
          editErrorText.textContent = 'Please enter a valid full name.';
          editError.hidden = false;
        }
        return;
      }

      if (saveProfileBtn) {
        saveProfileBtn.disabled = true;
        saveProfileBtn.textContent = 'Saving...';
      }

      try {
        const resp = await AdminAuth.fetch(`/api/persons/${personId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: json.stringify ? JSON.stringify({ name: newName }) : `{"name": "${newName}"}`,
        });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          closeModal(editModal);
          if (profileNameDisplay) profileNameDisplay.textContent = newName;
          showSuccess(`Profile name updated to "${newName}".`);
        } else {
          const msg = data.error && data.error.message ? data.error.message : 'Update failed.';
          if (editError && editErrorText) {
            editErrorText.textContent = msg;
            editError.hidden = false;
          }
        }
      } catch {
        if (editError && editErrorText) {
          editErrorText.textContent = 'Network error or server unavailable.';
          editError.hidden = false;
        }
      } finally {
        if (saveProfileBtn) {
          saveProfileBtn.disabled = false;
          saveProfileBtn.textContent = 'Save Changes';
        }
      }
    });
  }

  // Delete Profile
  if (deleteBtn && deleteModal) {
    deleteBtn.addEventListener('click', function () {
      openModal(deleteModal, confirmDeleteBtn);
    });
  }

  if (closeDeleteBtn) closeDeleteBtn.addEventListener('click', function () { closeModal(deleteModal); });
  if (cancelDeleteBtn) cancelDeleteBtn.addEventListener('click', function () { closeModal(deleteModal); });

  if (confirmDeleteBtn) {
    confirmDeleteBtn.addEventListener('click', async function () {
      if (!personId) return;
      confirmDeleteBtn.disabled = true;
      confirmDeleteBtn.textContent = 'Deleting...';

      try {
        const resp = await AdminAuth.fetch(`/api/persons/${personId}`, { method: 'DELETE' });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          window.location.href = '/manage';
        } else {
          showError((data.error && data.error.message) || 'Deletion failed.');
          closeModal(deleteModal);
        }
      } catch {
        showError('Network error. Could not delete profile.');
        closeModal(deleteModal);
      } finally {
        confirmDeleteBtn.disabled = false;
        confirmDeleteBtn.textContent = 'Delete Permanently';
      }
    });
  }

  // Delete Individual Photo
  document.querySelectorAll('.delete-photo-btn').forEach(function (btn) {
    btn.addEventListener('click', async function () {
      const imageId = btn.getAttribute('data-image-id');
      if (!personId || !imageId) return;

      if (!window.confirm('Delete this reference photo?')) return;

      btn.disabled = true;
      try {
        const resp = await AdminAuth.fetch(`/api/persons/${personId}/images/${imageId}`, { method: 'DELETE' });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          const card = document.getElementById(`photo-card-${imageId}`);
          if (card) card.remove();
          showSuccess('Reference photo deleted.');
        } else {
          showError((data.error && data.error.message) || 'Failed to delete photo.');
          btn.disabled = false;
        }
      } catch {
        showError('Network error. Could not delete photo.');
        btn.disabled = false;
      }
    });
  });

  // ESC key closes modals
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') {
      if (editModal && !editModal.hidden) closeModal(editModal);
      if (deleteModal && !deleteModal.hidden) closeModal(deleteModal);
    }
  });
})();

