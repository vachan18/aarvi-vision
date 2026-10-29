/**
 * Recognition History & Activity Log Management Module ([C1] Issue #26)
 * Handles historical event filtering, search, pagination, CSV export,
 * individual deletion, and clearing of activity audit records.
 * Strict Content Security Policy (CSP) compliant. Zero inline dependencies.
 */
(function () {
  'use strict';

  var PAGE_SIZE = 25;
  var currentOffset = 0;
  var totalRecords = 0;
  var searchDebounceTimer = null;

  // DOM Elements cache
  var searchInput = null;
  var personFilter = null;
  var startDateInput = null;
  var endDateInput = null;
  var resetFiltersBtn = null;
  var exportCsvBtn = null;
  var clearLogsBtn = null;
  var tableBody = null;
  var emptyState = null;
  var prevPageBtn = null;
  var nextPageBtn = null;
  var pageInfo = null;

  var statTotal = null;
  var statRecognized = null;
  var statUnknown = null;
  var statUnique = null;

  var errorBanner = null;
  var errorText = null;
  var successBanner = null;
  var successText = null;

  var clearModal = null;
  var confirmClearBtn = null;

  /**
   * Safe notification helpers
   */
  function showError(msg) {
    if (errorText && errorBanner) {
      errorText.textContent = msg;
      errorBanner.hidden = false;
      if (successBanner) successBanner.hidden = true;
    }
  }

  function showSuccess(msg) {
    if (successText && successBanner) {
      successText.textContent = msg;
      successBanner.hidden = false;
      if (errorBanner) errorBanner.hidden = true;
      setTimeout(function () {
        if (successBanner) successBanner.hidden = true;
      }, 5000);
    }
  }

  function clearBanners() {
    if (errorBanner) errorBanner.hidden = true;
    if (successBanner) successBanner.hidden = true;
  }

  /**
   * Format an ISO timestamp string into localized readable format.
   * @param {string} isoString
   * @returns {string}
   */
  function formatTimestamp(isoString) {
    if (!isoString) return 'N/A';
    try {
      var d = new Date(isoString);
      if (isNaN(d.getTime())) return isoString;
      return d.toLocaleDateString(undefined, {
        month: 'short',
        day: 'numeric',
        year: 'numeric'
      }) + ' ' + d.toLocaleTimeString(undefined, {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit'
      });
    } catch (e) {
      return isoString;
    }
  }

  /**
   * Build query parameters based on current filter values.
   * @param {boolean} includePagination
   * @returns {string}
   */
  function buildQueryParams(includePagination) {
    var params = [];

    var queryVal = searchInput ? searchInput.value.trim() : '';
    if (queryVal) {
      params.push('q=' + encodeURIComponent(queryVal));
    }

    var personVal = personFilter ? personFilter.value : '';
    if (personVal === 'recognized') {
      // Any recognized person
      // Handled in backend or query
    } else if (personVal === 'unknown') {
      params.push('person_id=-1');
    }

    var startVal = startDateInput ? startDateInput.value : '';
    if (startVal) {
      params.push('start_date=' + encodeURIComponent(startVal));
    }

    var endVal = endDateInput ? endDateInput.value : '';
    if (endVal) {
      params.push('end_date=' + encodeURIComponent(endVal));
    }

    if (includePagination) {
      params.push('limit=' + PAGE_SIZE);
      params.push('offset=' + currentOffset);
    }

    return params.join('&');
  }

  /**
   * Update the Export CSV link href attribute with current active filter criteria.
   */
  function updateExportLink() {
    if (!exportCsvBtn) return;
    var qs = buildQueryParams(false);
    exportCsvBtn.href = '/api/history/export' + (qs ? '?' + qs : '');
  }

  /**
   * Fetch telemetry stats from `/api/history/stats`.
   */
  function loadStats() {
    fetch('/api/history/stats')
      .then(function (resp) {
        return resp.json();
      })
      .then(function (data) {
        if (data.status === 'ok' && data.stats) {
          var s = data.stats;
          if (statTotal) statTotal.textContent = s.total_logs || '0';
          if (statRecognized) statRecognized.textContent = s.recognized_count || '0';
          if (statUnknown) statUnknown.textContent = s.unknown_count || '0';
          if (statUnique) statUnique.textContent = s.unique_persons || '0';
        }
      })
      .catch(function (err) {
        // Silently tolerate stats polling errors
      });
  }

  /**
   * Render history log records into the table.
   * @param {Array<Object>} logs
   */
  function renderLogs(logs) {
    if (!tableBody) return;

    // Clear existing rows safely
    while (tableBody.firstChild) {
      tableBody.removeChild(tableBody.firstChild);
    }

    if (!logs || logs.length === 0) {
      if (emptyState) emptyState.hidden = false;
      return;
    }

    if (emptyState) emptyState.hidden = true;

    logs.forEach(function (item) {
      var tr = document.createElement('tr');
      tr.className = 'history-row';
      tr.setAttribute('data-log-id', item.id);

      // 1. Thumbnail cell
      var tdThumb = document.createElement('td');
      tdThumb.className = 'cell-thumb';
      var thumbWrap = document.createElement('div');
      thumbWrap.className = 'history-thumb-wrap';

      if (item.thumbnail) {
        var img = document.createElement('img');
        img.className = 'history-thumb-img';
        img.src = item.thumbnail;
        img.alt = 'Face thumbnail of ' + (item.person_name || 'person');
        img.loading = 'lazy';
        thumbWrap.appendChild(img);
      } else {
        var avatar = document.createElement('div');
        avatar.className = 'history-thumb-placeholder';
        avatar.textContent = item.person_name ? item.person_name.charAt(0).toUpperCase() : '?';
        thumbWrap.appendChild(avatar);
      }
      tdThumb.appendChild(thumbWrap);
      tr.appendChild(tdThumb);

      // 2. Identity / Person Name cell
      var tdPerson = document.createElement('td');
      tdPerson.className = 'cell-person';
      var personGroup = document.createElement('div');
      personGroup.className = 'person-identity-group';

      var nameEl = document.createElement('span');
      nameEl.className = 'person-identity-name';
      nameEl.textContent = item.person_name || 'Unknown Person';
      personGroup.appendChild(nameEl);

      var statusBadge = document.createElement('span');
      if (item.status === 'recognized') {
        statusBadge.className = 'badge badge--success badge--sm';
        statusBadge.textContent = 'Recognized';
      } else {
        statusBadge.className = 'badge badge--warning badge--sm';
        statusBadge.textContent = 'Unknown';
      }
      personGroup.appendChild(statusBadge);
      tdPerson.appendChild(personGroup);
      tr.appendChild(tdPerson);

      // 3. Timestamp cell
      var tdTime = document.createElement('td');
      tdTime.className = 'cell-time';
      var timeEl = document.createElement('time');
      timeEl.setAttribute('datetime', item.timestamp || '');
      timeEl.textContent = formatTimestamp(item.timestamp);
      tdTime.appendChild(timeEl);
      tr.appendChild(tdTime);

      // 4. Confidence / Similarity cell
      var tdConf = document.createElement('td');
      tdConf.className = 'cell-conf';
      if (item.confidence !== null && item.confidence !== undefined) {
        var confVal = Number(item.confidence);
        var confPercent = Math.round(confVal * 100);
        var confBadge = document.createElement('span');
        confBadge.className = 'conf-badge' + (confPercent >= 70 ? ' conf-high' : (confPercent >= 40 ? ' conf-med' : ' conf-low'));
        confBadge.textContent = (confVal >= 1.0 ? confVal.toFixed(2) : (confPercent + '% (' + confVal.toFixed(3) + ')'));
        tdConf.appendChild(confBadge);
      } else {
        var naEl = document.createElement('span');
        naEl.className = 'text-muted';
        naEl.textContent = '—';
        tdConf.appendChild(naEl);
      }
      tr.appendChild(tdConf);

      // 5. Observed Expression cell
      var tdExpr = document.createElement('td');
      tdExpr.className = 'cell-expr';
      var exprLabel = (item.expression || 'neutral').toLowerCase();
      var exprBadge = document.createElement('span');
      exprBadge.className = 'badge badge--expr-' + exprLabel;
      exprBadge.textContent = exprLabel.charAt(0).toUpperCase() + exprLabel.slice(1);
      tdExpr.appendChild(exprBadge);
      tr.appendChild(tdExpr);

      // 6. Actions cell
      var tdActions = document.createElement('td');
      tdActions.className = 'cell-actions';
      var delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'btn-icon-action btn-icon-action--danger';
      delBtn.setAttribute('data-delete-id', item.id);
      delBtn.setAttribute('aria-label', 'Delete log entry ' + item.id);
      delBtn.title = 'Delete this record';

      // SVG Trash Icon
      var svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 24 24');
      svg.setAttribute('aria-hidden', 'true');
      svg.setAttribute('class', 'icon-action');
      var path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute(
        'd',
        'M3 6h18M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2'
      );
      path.setAttribute('fill', 'none');
      path.setAttribute('stroke', 'currentColor');
      path.setAttribute('stroke-width', '2');
      path.setAttribute('stroke-linecap', 'round');
      path.setAttribute('stroke-linejoin', 'round');
      svg.appendChild(path);
      delBtn.appendChild(svg);

      tdActions.appendChild(delBtn);
      tr.appendChild(tdActions);

      tableBody.appendChild(tr);
    });
  }

  /**
   * Update pagination indicators and buttons.
   */
  function updatePagination() {
    if (!pageInfo) return;

    if (totalRecords === 0) {
      pageInfo.textContent = 'Showing 0 of 0 records';
      if (prevPageBtn) prevPageBtn.disabled = true;
      if (nextPageBtn) nextPageBtn.disabled = true;
      return;
    }

    var start = currentOffset + 1;
    var end = Math.min(currentOffset + PAGE_SIZE, totalRecords);
    pageInfo.textContent = 'Showing ' + start + '–' + end + ' of ' + totalRecords + ' records';

    if (prevPageBtn) prevPageBtn.disabled = currentOffset <= 0;
    if (nextPageBtn) nextPageBtn.disabled = currentOffset + PAGE_SIZE >= totalRecords;
  }

  /**
   * Fetch and display history records from `/api/history`.
   */
  function loadHistory() {
    updateExportLink();
    var qs = buildQueryParams(true);
    var url = '/api/history' + (qs ? '?' + qs : '');

    fetch(url)
      .then(function (resp) {
        if (!resp.ok) throw new Error('Failed to load history (HTTP ' + resp.status + ')');
        return resp.json();
      })
      .then(function (data) {
        if (data.status === 'ok') {
          totalRecords = data.total || 0;
          renderLogs(data.logs || []);
          updatePagination();
        }
      })
      .catch(function (err) {
        showError(err.message || 'Could not load recognition history.');
      });
  }

  /**
   * Delete an individual log record.
   * @param {number|string} logId
   */
  function deleteLog(logId) {
    if (!logId) return;

    fetch('/api/history/' + encodeURIComponent(logId), {
      method: 'DELETE'
    })
      .then(function (resp) {
        return resp.json();
      })
      .then(function (data) {
        if (data.status === 'ok') {
          showSuccess('Record deleted.');
          loadHistory();
          loadStats();
        } else {
          showError(data.error && data.error.message ? data.error.message : 'Could not delete record.');
        }
      })
      .catch(function (err) {
        showError('Network error while deleting record.');
      });
  }

  /**
   * Open the clear history confirmation modal.
   */
  function openClearModal() {
    if (clearModal) {
      clearModal.hidden = false;
      var closeBtn = clearModal.querySelector('.modal-close-btn');
      if (closeBtn) closeBtn.focus();
    }
  }

  /**
   * Close any open modals.
   */
  function closeModal() {
    if (clearModal) clearModal.hidden = true;
  }

  /**
   * Execute clearing of all history records.
   */
  function executeClearAll() {
    fetch('/api/history', { method: 'DELETE' })
      .then(function (resp) {
        return resp.json();
      })
      .then(function (data) {
        closeModal();
        if (data.status === 'ok') {
          showSuccess('Recognition history cleared successfully.');
          currentOffset = 0;
          loadHistory();
          loadStats();
        } else {
          showError(data.error && data.error.message ? data.error.message : 'Could not clear history.');
        }
      })
      .catch(function (err) {
        closeModal();
        showError('Network error while clearing history.');
      });
  }

  /**
   * Initialize event handlers and DOM queries.
   */
  function init() {
    searchInput = document.getElementById('history-search');
    personFilter = document.getElementById('person-filter');
    startDateInput = document.getElementById('start-date');
    endDateInput = document.getElementById('end-date');
    resetFiltersBtn = document.getElementById('reset-filters-btn');
    exportCsvBtn = document.getElementById('export-csv-btn');
    clearLogsBtn = document.getElementById('clear-logs-btn');
    tableBody = document.getElementById('history-table-body');
    emptyState = document.getElementById('history-empty-state');
    prevPageBtn = document.getElementById('prev-page-btn');
    nextPageBtn = document.getElementById('next-page-btn');
    pageInfo = document.getElementById('page-info');

    statTotal = document.getElementById('stat-total-logs');
    statRecognized = document.getElementById('stat-recognized-count');
    statUnknown = document.getElementById('stat-unknown-count');
    statUnique = document.getElementById('stat-unique-persons');

    errorBanner = document.getElementById('history-error');
    errorText = document.getElementById('history-error-text');
    successBanner = document.getElementById('history-success');
    successText = document.getElementById('history-success-text');

    clearModal = document.getElementById('clear-modal');
    confirmClearBtn = document.getElementById('confirm-clear-btn');

    // Search input with debounce
    if (searchInput) {
      searchInput.addEventListener('input', function () {
        clearTimeout(searchDebounceTimer);
        searchDebounceTimer = setTimeout(function () {
          currentOffset = 0;
          loadHistory();
        }, 280);
      });
    }

    // Filter changes
    if (personFilter) {
      personFilter.addEventListener('change', function () {
        currentOffset = 0;
        loadHistory();
      });
    }

    if (startDateInput) {
      startDateInput.addEventListener('change', function () {
        currentOffset = 0;
        loadHistory();
      });
    }

    if (endDateInput) {
      endDateInput.addEventListener('change', function () {
        currentOffset = 0;
        loadHistory();
      });
    }

    // Quick date filter buttons
    document.addEventListener('click', function (event) {
      var target = event.target;
      var quickBtn = target && target.closest ? target.closest('[data-quick-date]') : null;
      if (!quickBtn) return;

      var mode = quickBtn.getAttribute('data-quick-date');
      var now = new Date();

      if (mode === 'today') {
        var todayStr = now.toISOString().slice(0, 10);
        if (startDateInput) startDateInput.value = todayStr;
        if (endDateInput) endDateInput.value = todayStr;
      } else if (mode === 'week') {
        var lastWeek = new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000);
        if (startDateInput) startDateInput.value = lastWeek.toISOString().slice(0, 10);
        if (endDateInput) endDateInput.value = now.toISOString().slice(0, 10);
      } else if (mode === 'all') {
        if (startDateInput) startDateInput.value = '';
        if (endDateInput) endDateInput.value = '';
      }

      currentOffset = 0;
      loadHistory();
    });

    // Reset filters
    if (resetFiltersBtn) {
      resetFiltersBtn.addEventListener('click', function () {
        if (searchInput) searchInput.value = '';
        if (personFilter) personFilter.value = '';
        if (startDateInput) startDateInput.value = '';
        if (endDateInput) endDateInput.value = '';
        currentOffset = 0;
        clearBanners();
        loadHistory();
      });
    }

    // Pagination
    if (prevPageBtn) {
      prevPageBtn.addEventListener('click', function () {
        if (currentOffset > 0) {
          currentOffset = Math.max(0, currentOffset - PAGE_SIZE);
          loadHistory();
        }
      });
    }

    if (nextPageBtn) {
      nextPageBtn.addEventListener('click', function () {
        if (currentOffset + PAGE_SIZE < totalRecords) {
          currentOffset += PAGE_SIZE;
          loadHistory();
        }
      });
    }

    // Table action buttons (individual deletion)
    if (tableBody) {
      tableBody.addEventListener('click', function (event) {
        var target = event.target;
        var btn = target && target.closest ? target.closest('[data-delete-id]') : null;
        if (!btn) return;

        var logId = btn.getAttribute('data-delete-id');
        if (logId) {
          deleteLog(logId);
        }
      });
    }

    // Clear history modal controls
    if (clearLogsBtn) {
      clearLogsBtn.addEventListener('click', openClearModal);
    }

    if (confirmClearBtn) {
      confirmClearBtn.addEventListener('click', executeClearAll);
    }

    // Modal close triggers
    document.addEventListener('click', function (event) {
      var target = event.target;
      if (target && target.closest && target.closest('[data-close-modal]')) {
        closeModal();
      }
      if (target && target.classList && target.classList.contains('modal-overlay')) {
        closeModal();
      }
    });

    document.addEventListener('keydown', function (event) {
      if (event.key === 'Escape') {
        closeModal();
      }
    });

    // Initial data load
    loadStats();
    loadHistory();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
