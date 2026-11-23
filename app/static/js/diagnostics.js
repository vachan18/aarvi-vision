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
  const schemaVerVal = document.getElementById('diag-schema-ver-val');
  const queueDropVal = document.getElementById('diag-queue-droprate-val');
  const reindexBanner = document.getElementById('reindex-alert-banner');
  const reindexBtn = document.getElementById('reindex-embeddings-btn');
  const reindexCount = document.getElementById('reindex-alert-count');

  const diagError = document.getElementById('diag-error');
  const diagErrorText = document.getElementById('diag-error-text');
  const diagSuccess = document.getElementById('diag-success');
  const diagSuccessText = document.getElementById('diag-success-text');

  const recomputeBtn = document.getElementById('recompute-embeddings-btn');
  const clearCacheBtn = document.getElementById('clear-cache-btn');
  const runBenchmarkBtn = document.getElementById('run-benchmark-btn');
  const benchmarkResults = document.getElementById('benchmark-results');
  const benchFpsVal = document.getElementById('bench-fps-val');
  const benchLatencyVal = document.getElementById('bench-latency-val');
  const benchDetectVal = document.getElementById('bench-detect-val');
  const benchEmbedVal = document.getElementById('bench-embed-val');
  const benchExprVal = document.getElementById('bench-expr-val');
  const benchRecsList = document.getElementById('bench-recommendations-list');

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
        // Show only what the server reports; never substitute guessed values.
        const env = data.environment || {};
        if (pythonVal) pythonVal.textContent = env.python || 'Not reported';
        if (opencvVal) opencvVal.textContent = env.opencv || 'Not reported';
        if (osVal) osVal.textContent = env.os || 'Not reported';
        if (memoryVal) {
          memoryVal.textContent = env.process_memory_mb > 0 ? `${env.process_memory_mb} MB` : 'Not available on this system';
        }

        renderModelStatus(data.models || {});

        const db = data.database || {};
        if (personsVal) personsVal.textContent = db.persons_count || 0;
        if (imagesVal) imagesVal.textContent = db.images_count || 0;
        if (embeddingsVal) embeddingsVal.textContent = db.embeddings_count || 0;
        if (logsVal) logsVal.textContent = db.logs_count || 0;
        if (dbSizeVal) dbSizeVal.textContent = formatBytes(db.size_bytes);

        // [D5] Migration version
        if (schemaVerVal) {
          fetch('/api/database/migrations')
            .then(r => r.json())
            .then(m => {
              if (m.status === 'ok') schemaVerVal.textContent = `v${m.current_version}`;
            })
            .catch(() => {});
        }

        // [D4] Queue drop rate
        const q = data.request_queue || {};
        if (queueDropVal) {
          queueDropVal.textContent = `${q.drop_rate_percent || 0}% (${q.dropped_frames || 0} dropped)`;
        }

        // [D6] Embedding versioning & re-indexing banner
        const recognizerMeta = (data.models && data.models.face_recognizer) || {};
        if (reindexBanner) {
          reindexBanner.hidden = !recognizerMeta.needs_reindexing;
          const staleCount = Number(recognizerMeta.legacy_embeddings_count) || 0;
          if (reindexCount && staleCount > 0) {
            reindexCount.textContent = staleCount === 1
              ? '1 stored face record was'
              : `${staleCount} stored face records were`;
          }
        }
      } else {
        showError('Failed to load system diagnostics telemetry.');
        markModelsUnknown();
      }
    } catch {
      showError('Network error or server unavailable.');
      markModelsUnknown();
    }
  }

  // Model readiness comes from the server's own report (models.<key>.loaded).
  const MODEL_KEYS = ['face_detector', 'face_recognizer', 'expression_classifier'];

  function setStatusBadge(el, state, text) {
    if (!el) return;
    el.className = 'badge ' + (state === 'ok' ? 'badge--success' : state === 'down' ? 'badge--danger' : 'badge--neutral');
    el.textContent = text;
  }

  function renderModelStatus(models) {
    let loaded = 0;
    MODEL_KEYS.forEach(function (key) {
      const m = models[key];
      const badge = document.getElementById('model-status-' + key);
      if (!m) {
        setStatusBadge(badge, 'unknown', 'Not reported');
        return;
      }
      if (m.loaded) loaded += 1;
      setStatusBadge(badge, m.loaded ? 'ok' : 'down', m.loaded ? 'Loaded' : 'Not loaded');
    });
    setStatusBadge(document.getElementById('models-loaded-badge'), loaded === MODEL_KEYS.length ? 'ok' : 'down',
      loaded + ' of ' + MODEL_KEYS.length + ' loaded');
    setStatusBadge(document.getElementById('overall-health-badge'), loaded === MODEL_KEYS.length ? 'ok' : 'down',
      loaded === MODEL_KEYS.length ? 'Operational' : 'Needs attention');
  }

  function markModelsUnknown() {
    MODEL_KEYS.forEach(function (key) {
      setStatusBadge(document.getElementById('model-status-' + key), 'unknown', 'Unavailable');
    });
    setStatusBadge(document.getElementById('models-loaded-badge'), 'unknown', 'Unavailable');
    setStatusBadge(document.getElementById('overall-health-badge'), 'down', 'Unavailable');
  }

  if (recomputeBtn) {
    recomputeBtn.addEventListener('click', async function () {
      if (!window.confirm('Recompute all face embeddings across the entire database? This might take a few moments.')) {
        return;
      }

      recomputeBtn.disabled = true;
      recomputeBtn.textContent = 'Recomputing...';

      try {
        const resp = await AdminAuth.fetch('/api/diagnostics/recompute', { method: 'POST' });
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
        const resp = await AdminAuth.fetch('/api/diagnostics/clear-cache', { method: 'POST' });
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

  if (reindexBtn) {
    reindexBtn.addEventListener('click', async function () {
      reindexBtn.disabled = true;
      reindexBtn.textContent = 'Re-indexing...';
      try {
        const resp = await AdminAuth.fetch('/api/diagnostics/reindex-embeddings', { method: 'POST' });
        const data = await resp.json();
        if (resp.status === 200 && data.status === 'ok') {
          showSuccess(data.message || 'All facial embeddings re-indexed with active model signature.');
          if (reindexBanner) reindexBanner.hidden = true;
          loadDiagnostics();
        } else {
          showError((data.error && data.error.message) || 'Failed to re-index embeddings.');
        }
      } catch {
        showError('Network error during re-indexing.');
      } finally {
        reindexBtn.disabled = false;
        reindexBtn.textContent = 'Re-index now';
      }
    });
  }

  if (runBenchmarkBtn) {
    runBenchmarkBtn.addEventListener('click', async function () {
      runBenchmarkBtn.disabled = true;
      runBenchmarkBtn.textContent = 'Benchmarking...';
      clearFeedback();
      try {
        const resp = await AdminAuth.fetch('/api/benchmark?iterations=5', { method: 'POST' });
        const data = await resp.json();
        if (resp.status === 200 && data.status === 'ok') {
          if (benchmarkResults) benchmarkResults.hidden = false;
          if (benchFpsVal) benchFpsVal.textContent = `${data.fps} FPS`;
          if (benchLatencyVal) benchLatencyVal.textContent = `${data.total_latency.avg_ms} ms`;
          if (benchDetectVal) benchDetectVal.textContent = `${data.stages.detection.avg_ms} ms`;
          if (benchEmbedVal) benchEmbedVal.textContent = `${data.stages.face_embedding.avg_ms} ms`;
          if (benchExprVal) benchExprVal.textContent = `${data.stages.expression_classification.avg_ms} ms`;

          if (benchRecsList) {
            benchRecsList.innerHTML = '';
            (data.recommendations || []).forEach(rec => {
              const li = document.createElement('li');
              li.textContent = rec;
              benchRecsList.appendChild(li);
            });
          }
          showSuccess(`Performance benchmark completed across ${data.iterations} iterations (${data.fps} FPS).`);
        } else {
          showError((data.error && data.error.message) || 'Benchmark run failed.');
        }
      } catch {
        showError('Network error while running performance benchmark.');
      } finally {
        runBenchmarkBtn.disabled = false;
        runBenchmarkBtn.textContent = 'Run Hardware Benchmark';
      }
    });
  }

  // Initial load
  loadDiagnostics();
})();

