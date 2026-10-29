/**
 * diagnostics.js - System diagnostics and model telemetry dashboard controller ([C10] Issue #35).
 * Strictly adheres to CSP: no inline handlers, full keyboard accessibility.
 */
(function () {
  'use strict';

  const pythonVal = document.getElementById('diag-python-val');
  const opencvVal = document.getElementById('diag-opencv-val');
  const osVal = document.getElementById('diag-os-val');
  const memoryVal = document.getElementById('diag-memory-val');

  const personsVal = document.getElementById('diag-persons-val');
  const imagesVal = document.getElementById('diag-images-val');
  const embeddingsVal = document.getElementById('diag-embeddings-val');
  const logsVal = document.getElementById('diag-logs-val');
  const dbSizeVal = document.getElementById('diag-dbsize-val');

  const diagError = document.getElementById('diag-error');
  const diagErrorText = document.getElementById('diag-error-text');
  const diagSuccess = document.getElementById('diag-success');
  const diagSuccessText = document.getElementById('diag-success-text');

  const recomputeBtn = document.getElementById('recompute-embeddings-btn');
  const clearCacheBtn = document.getElementById('clear-cache-btn');

  function clearFeedback() {
    if (diagError) diagError.hidden = true;
    if (diagSuccess) diagSuccess.hidden = true;
  }

  function showError(msg) {
    clearFeedback();
    if (diagError && diagErrorText) {
      diagErrorText.textContent = msg;
      diagError.hidden = false;
      diagError.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function showSuccess(msg) {
    clearFeedback();
    if (diagSuccess && diagSuccessText) {
      diagSuccessText.textContent = msg;
      diagSuccess.hidden = false;
      diagSuccess.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
    }
  }

  function formatBytes(bytes) {
    if (!bytes || bytes === 0) return '0 KB';
    const k = 1024;
    const sizes = ['Bytes', 'KB', 'MB', 'GB'];
    const i = Math.floor(Math.log(bytes) / Math.log(k));
    return parseFloat((bytes / Math.pow(k, i)).toFixed(2)) + ' ' + sizes[i];
  }

  async function loadDiagnostics() {
    try {
      const resp = await fetch('/api/diagnostics');
      const data = await resp.json();

      if (resp.status === 200 && data.status === 'ok') {
        const env = data.environment || {};
        if (pythonVal) pythonVal.textContent = env.python || '3.12';
        if (opencvVal) opencvVal.textContent = env.opencv || '4.13.0';
        if (osVal) osVal.textContent = env.os || 'Windows';
        if (memoryVal) {
          memoryVal.textContent = env.process_memory_mb > 0 ? `${env.process_memory_mb} MB` : 'Dynamic';
        }

        const db = data.database || {};
        if (personsVal) personsVal.textContent = db.persons_count || 0;
        if (imagesVal) imagesVal.textContent = db.images_count || 0;
        if (embeddingsVal) embeddingsVal.textContent = db.embeddings_count || 0;
        if (logsVal) logsVal.textContent = db.logs_count || 0;
        if (dbSizeVal) dbSizeVal.textContent = formatBytes(db.size_bytes);
      } else {
        showError('Failed to load system diagnostics telemetry.');
      }
    } catch {
      showError('Network error or server unavailable.');
    }
  }

  if (recomputeBtn) {
    recomputeBtn.addEventListener('click', async function () {
      if (!window.confirm('Recompute all face embeddings across the entire database? This might take a few moments.')) {
        return;
      }

      recomputeBtn.disabled = true;
      recomputeBtn.textContent = 'Recomputing...';

      try {
        const resp = await fetch('/api/diagnostics/recompute', { method: 'POST' });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          showSuccess(data.message || 'All face embeddings recomputed successfully.');
          loadDiagnostics();
        } else {
          showError((data.error && data.error.message) || 'Failed to recompute embeddings.');
        }
      } catch {
        showError('Network error during embedding recomputation.');
      } finally {
        recomputeBtn.disabled = false;
        recomputeBtn.textContent = 'Recompute All Embeddings';
      }
    });
  }

  if (clearCacheBtn) {
    clearCacheBtn.addEventListener('click', async function () {
      clearCacheBtn.disabled = true;
      try {
        const resp = await fetch('/api/diagnostics/clear-cache', { method: 'POST' });
        const data = await resp.json();

        if (resp.status === 200 && data.status === 'ok') {
          showSuccess('Memory caches released and garbage collected.');
          loadDiagnostics();
        } else {
          showError('Failed to clear cache.');
        }
      } catch {
        showError('Network error clearing cache.');
      } finally {
        clearCacheBtn.disabled = false;
      }
    });
  }

  // Initial load
  loadDiagnostics();
})();
