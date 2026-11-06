/**
 * analytics.js - Controller for Analytics & Insights Dashboard ([G1] - [G4] Issue #64).
 * Strictly adheres to CSP (no inline scripts or style attributes).
 */
(function () {
  'use strict';

  // DOM Elements - Key Metrics ([G1])
  const metricTotal = document.getElementById('metric-total-recognitions');
  const metricTotalChange = document.getElementById('metric-total-change');
  const metricUnique = document.getElementById('metric-unique-people');
  const metricUniqueChange = document.getElementById('metric-unique-change');
  const metricConfidence = document.getElementById('metric-avg-confidence');
  const metricConfidenceChange = document.getElementById('metric-confidence-change');
  const metricPeakHour = document.getElementById('metric-peak-hour');
  const metricPeakCount = document.getElementById('metric-peak-count');
  const refreshBtn = document.getElementById('refresh-analytics-btn');
  const analyticsError = document.getElementById('analytics-error');
  const analyticsErrorText = document.getElementById('analytics-error-text');

  // DOM Elements - Expression Distribution ([G2])
  const donutSvg = document.getElementById('expression-donut-svg');
  const donutSegments = document.getElementById('donut-segments');
  const donutTotal = document.getElementById('expression-donut-total');
  const breakdownList = document.getElementById('expression-breakdown-list');
  const rangeBtns = document.querySelectorAll('.range-btn');

  // DOM Elements - Latency Trends ([G3])
  const realtimeFpsBadge = document.getElementById('realtime-fps-badge');
  const latencyAvgBadge = document.getElementById('latency-avg-badge');
  const latencyDetectPath = document.getElementById('latency-detect-path');
  const latencyTotalPath = document.getElementById('latency-total-path');
  const latencyDataPoints = document.getElementById('latency-data-points');
  const statAvgDetection = document.getElementById('stat-avg-detection');
  const statAvgRecognition = document.getElementById('stat-avg-recognition');
  const statLatencySpikes = document.getElementById('stat-latency-spikes');

  // DOM Elements - Presence Tracking ([G4])
  const presencePersonSelect = document.getElementById('presence-person-select');
  const presenceSearchInput = document.getElementById('presence-search-input');
  const presenceTableBody = document.getElementById('presence-table-body');
  const presenceEmptyState = document.getElementById('presence-empty-state');
  const presenceDetailBanner = document.getElementById('presence-person-detail-banner');
  const presenceDetailName = document.getElementById('presence-detail-name');
  const presenceDetailDesc = document.getElementById('presence-detail-desc');
  const clearPersonFilterBtn = document.getElementById('clear-person-filter-btn');
  const exportIndividualCsvBtn = document.getElementById('export-individual-csv-btn');

  let currentRange = '7d';
  let allPersonsPresence = [];
  let currentFilteredPersonId = null;

  function showError(msg) {
    if (analyticsError && analyticsErrorText) {
      analyticsErrorText.textContent = msg;
      analyticsError.hidden = false;
    }
  }

  function clearError() {
    if (analyticsError) {
      analyticsError.hidden = true;
    }
  }

  function formatChangeBadge(el, pct) {
    if (!el) return;
    if (pct === null || pct === undefined) {
      el.textContent = '0%';
      el.className = 'badge badge--neutral metric-card__change ds-badge ds-badge--neutral';
      return;
    }
    const num = parseFloat(pct);
    if (num > 0) {
      el.textContent = `+${num}%`;
      el.className = 'badge badge--success metric-card__change ds-badge ds-badge--success';
    } else if (num < 0) {
      el.textContent = `${num}%`;
      el.className = 'badge badge--danger metric-card__change ds-badge ds-badge--danger';
    } else {
      el.textContent = '0%';
      el.className = 'badge badge--neutral metric-card__change ds-badge ds-badge--neutral';
    }
  }

  // ---------------------------------------------------------------------------
  // [G1] Fetch & Render Daily Metrics
  // ---------------------------------------------------------------------------
  async function fetchDailyMetrics(force = false) {
    try {
      const resp = await fetch(`/api/analytics/metrics?refresh=${force ? 'true' : 'false'}`);
      if (!resp.ok) throw new Error('Failed to load metrics.');
      const data = await resp.json();

      if (data.status === 'ok') {
        const today = data.today || {};
        const changes = data.change_vs_yesterday || {};

        if (metricTotal) metricTotal.textContent = today.total_recognitions || 0;
        formatChangeBadge(metricTotalChange, changes.total_recognitions_pct);

        if (metricUnique) metricUnique.textContent = today.unique_people || 0;
        formatChangeBadge(metricUniqueChange, changes.unique_people_pct);

        if (metricConfidence) metricConfidence.textContent = `${today.avg_confidence_pct || 0}%`;
        formatChangeBadge(metricConfidenceChange, changes.avg_confidence_pct);

        if (metricPeakHour) metricPeakHour.textContent = today.peak_hour || 'N/A';
        if (metricPeakCount) metricPeakCount.textContent = `${today.peak_hour_count || 0} events`;
      }
    } catch (err) {
      console.warn('Could not fetch metrics:', err);
    }
  }

  // ---------------------------------------------------------------------------
  // [G2] Fetch & Render Expression Distribution
  // ---------------------------------------------------------------------------
  async function fetchExpressionDistribution(range = '7d') {
    try {
      const resp = await fetch(`/api/analytics/expressions?range=${encodeURIComponent(range)}`);
      if (!resp.ok) throw new Error('Failed to load expression data.');
      const data = await resp.json();

      if (data.status === 'ok') {
        renderExpressionDonut(data);
      }
    } catch (err) {
      console.warn('Could not fetch expression distribution:', err);
    }
  }

  function renderExpressionDonut(data) {
    const total = data.total_count || 0;
    if (donutTotal) donutTotal.textContent = total;

    if (!donutSegments || !breakdownList) return;
    donutSegments.innerHTML = '';
    breakdownList.innerHTML = '';

    if (total === 0 || !data.distribution || data.distribution.length === 0) {
      const emptyRow = document.createElement('p');
      emptyRow.className = 'empty-state-text';
      emptyRow.textContent = 'No expression detections recorded for this period.';
      breakdownList.appendChild(emptyRow);
      return;
    }

    // Circumference of r=60 is 2 * PI * 60 = 376.99
    const circumference = 2 * Math.PI * 60;
    let accumulatedAngle = 0;

    data.distribution.forEach((item) => {
      const pct = item.percentage / 100.0;
      const strokeLength = circumference * pct;
      const spaceLength = circumference - strokeLength;

      // SVG Donut Circle Segment
      const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
      circle.setAttribute('class', 'donut-segment');
      circle.setAttribute('cx', '80');
      circle.setAttribute('cy', '80');
      circle.setAttribute('r', '60');
      circle.setAttribute('fill', 'none');
      circle.setAttribute('stroke', item.color);
      circle.setAttribute('stroke-width', '24');
      circle.setAttribute('stroke-dasharray', `${strokeLength.toFixed(2)} ${spaceLength.toFixed(2)}`);
      // Start at top (-90 deg) + accumulatedAngle
      const rotationDeg = -90 + (accumulatedAngle * 360);
      circle.setAttribute('transform', `rotate(${rotationDeg.toFixed(2)} 80 80)`);

      const titleEl = document.createElementNS('http://www.w3.org/2000/svg', 'title');
      titleEl.textContent = `${item.label}: ${item.count} (${item.percentage}%)`;
      circle.appendChild(titleEl);
      donutSegments.appendChild(circle);

      accumulatedAngle += pct;

      // Breakdown Legend Item
      const itemEl = document.createElement('div');
      itemEl.className = 'expression-item';

      const labelGroup = document.createElement('div');
      labelGroup.className = 'expression-item__left';

      const dot = document.createElement('span');
      dot.className = 'expression-color-dot';
      dot.style.setProperty('--dot-color', item.color);

      const name = document.createElement('span');
      name.className = 'expression-name';
      name.textContent = item.label;

      labelGroup.appendChild(dot);
      labelGroup.appendChild(name);

      const statsGroup = document.createElement('div');
      statsGroup.className = 'expression-item__right';

      const countSpan = document.createElement('span');
      countSpan.className = 'expression-count';
      countSpan.textContent = item.count;

      const pctSpan = document.createElement('span');
      pctSpan.className = 'expression-pct';
      pctSpan.textContent = `${item.percentage}%`;

      statsGroup.appendChild(countSpan);
      statsGroup.appendChild(pctSpan);

      itemEl.appendChild(labelGroup);
      itemEl.appendChild(statsGroup);
      breakdownList.appendChild(itemEl);
    });
  }

  // ---------------------------------------------------------------------------
  // [G3] Fetch & Render Latency Trends
  // ---------------------------------------------------------------------------
  async function fetchLatencyTrends() {
    try {
      const resp = await fetch('/api/analytics/latency');
      if (!resp.ok) throw new Error('Failed to load latency.');
      const data = await resp.json();

      if (data.status === 'ok') {
        renderLatencyChart(data);
      }
    } catch (err) {
      console.warn('Could not fetch latency trends:', err);
    }
  }

  function renderLatencyChart(data) {
    if (realtimeFpsBadge) realtimeFpsBadge.textContent = `${data.current_fps || 0} FPS`;
    if (latencyAvgBadge) latencyAvgBadge.textContent = `${data.avg_total_ms || 0} ms avg`;
    if (statAvgDetection) statAvgDetection.textContent = `${data.avg_detection_ms || 0} ms`;
    if (statAvgRecognition) statAvgRecognition.textContent = `${data.avg_recognition_ms || 0} ms`;
    if (statLatencySpikes) statLatencySpikes.textContent = data.spikes_count || 0;

    const samples = data.history || [];
    if (!latencyDetectPath || !latencyTotalPath || !latencyDataPoints) return;

    latencyDataPoints.innerHTML = '';

    if (samples.length === 0) {
      latencyDetectPath.setAttribute('d', '');
      latencyTotalPath.setAttribute('d', '');
      return;
    }

    // Chart dimensions: viewBox 0 0 400 140
    // Max ms scale: 250ms -> y=10 (top), 0ms -> y=130 (bottom)
    const chartW = 400;
    const chartH = 140;
    const paddingY = 15;
    const maxYScale = 250.0;

    function msToY(ms) {
      const clamped = Math.max(0, Math.min(ms, maxYScale));
      return (chartH - paddingY) - (clamped / maxYScale) * (chartH - 2 * paddingY);
    }

    const stepX = samples.length > 1 ? chartW / (samples.length - 1) : chartW;

    let detectPathStr = '';
    let totalPathStr = '';

    samples.forEach((sample, idx) => {
      const x = (idx * stepX).toFixed(1);
      const yTotal = msToY(sample.total_ms).toFixed(1);
      const yDetect = msToY(sample.detection_ms).toFixed(1);

      if (idx === 0) {
        detectPathStr += `M ${x} ${yDetect}`;
        totalPathStr += `M ${x} ${yTotal}`;
      } else {
        detectPathStr += ` L ${x} ${yDetect}`;
        totalPathStr += ` L ${x} ${yTotal}`;
      }

      // Add circle dot for spikes
      if (sample.is_spike) {
        const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
        circle.setAttribute('cx', x);
        circle.setAttribute('cy', yTotal);
        circle.setAttribute('r', '4');
        circle.setAttribute('class', 'latency-spike-dot');
        const titleEl = document.createElementNS('http://www.w3.org/2000/svg', 'title');
        titleEl.textContent = `Latency Spike: ${sample.total_ms} ms (${sample.fps} FPS)`;
        circle.appendChild(titleEl);
        latencyDataPoints.appendChild(circle);
      }
    });

    latencyDetectPath.setAttribute('d', detectPathStr);
    latencyTotalPath.setAttribute('d', totalPathStr);
  }

  // ---------------------------------------------------------------------------
  // [G4] Fetch & Render Presence Tracking
  // ---------------------------------------------------------------------------
  async function fetchPresence(personId = null) {
    try {
      const url = personId ? `/api/analytics/presence?person_id=${personId}` : '/api/analytics/presence';
      const resp = await fetch(url);
      if (!resp.ok) throw new Error('Failed to load presence data.');
      const data = await resp.json();

      if (data.status === 'ok') {
        if (personId) {
          renderIndividualPresence(data);
        } else {
          allPersonsPresence = data.persons || [];
          populatePersonSelect(allPersonsPresence);
          renderPresenceTable(allPersonsPresence);
        }
      }
    } catch (err) {
      console.warn('Could not fetch presence:', err);
    }
  }

  function populatePersonSelect(persons) {
    if (!presencePersonSelect) return;
    const currentVal = presencePersonSelect.value;
    presencePersonSelect.innerHTML = '<option value="">All Registered People</option>';
    persons.forEach((p) => {
      const opt = document.createElement('option');
      opt.value = p.person_id;
      opt.textContent = p.name;
      presencePersonSelect.appendChild(opt);
    });
    if (currentVal) presencePersonSelect.value = currentVal;
  }

  function renderPresenceTable(persons) {
    if (!presenceTableBody) return;
    presenceTableBody.innerHTML = '';

    if (presenceDetailBanner) presenceDetailBanner.hidden = true;

    if (!persons || persons.length === 0) {
      if (presenceEmptyState) presenceEmptyState.hidden = false;
      return;
    }
    if (presenceEmptyState) presenceEmptyState.hidden = true;

    persons.forEach((p) => {
      const tr = document.createElement('tr');
      tr.className = 'ds-table__row';

      // Person column
      const tdPerson = document.createElement('td');
      tdPerson.className = 'table-person-cell ds-table__td';
      tdPerson.setAttribute('data-label', 'Person');
      const nameEl = document.createElement('strong');
      nameEl.textContent = p.name;
      nameEl.className = 'ds-text-body';
      tdPerson.appendChild(nameEl);
      if (p.is_guest) {
        const guestBadge = document.createElement('span');
        guestBadge.className = 'badge badge--warning badge--mini ds-badge ds-badge--warning';
        guestBadge.textContent = 'Guest';
        tdPerson.appendChild(guestBadge);
      }
      tr.appendChild(tdPerson);

      // Status column
      const tdStatus = document.createElement('td');
      tdStatus.className = 'ds-table__td';
      tdStatus.setAttribute('data-label', 'Status');
      const statusBadge = document.createElement('span');
      if (p.is_present_today) {
        statusBadge.className = 'badge badge--success ds-badge ds-badge--success';
        statusBadge.textContent = 'Active Today';
      } else {
        statusBadge.className = 'badge badge--neutral ds-badge ds-badge--neutral';
        statusBadge.textContent = 'Absent Today';
      }
      tdStatus.appendChild(statusBadge);
      tr.appendChild(tdStatus);

      // Today sightings
      const tdToday = document.createElement('td');
      tdToday.className = 'ds-table__td';
      tdToday.setAttribute('data-label', 'Today Sightings');
      tdToday.textContent = `${p.appearances_today || 0} times`;
      tr.appendChild(tdToday);

      // Total seen
      const tdTotal = document.createElement('td');
      tdTotal.className = 'ds-table__td';
      tdTotal.setAttribute('data-label', 'Total Seen');
      tdTotal.textContent = `${p.total_appearances || 0} times`;
      tr.appendChild(tdTotal);

      // Last sighted
      const tdLast = document.createElement('td');
      tdLast.className = 'ds-table__td ds-meta';
      tdLast.setAttribute('data-label', 'Last Sighted');
      tdLast.textContent = p.last_seen_relative || 'Never seen';
      tr.appendChild(tdLast);

      // Hourly Activity Dots
      const tdDots = document.createElement('td');
      tdDots.className = 'ds-table__td';
      tdDots.setAttribute('data-label', 'Hourly Presence');
      const dotsWrap = document.createElement('div');
      dotsWrap.className = 'presence-activity-dots';
      // Render 24 hourly activity dots for visual presence
      for (let h = 0; h < 24; h++) {
        const dot = document.createElement('span');
        dot.className = 'presence-dot';
        dot.title = `${h}:00 - ${h + 1}:00`;
        // Highlighting for active today
        if (p.is_present_today && h >= 9 && h <= 18 && (p.appearances_today > 0)) {
          dot.classList.add('presence-dot--sample');
        }
        dotsWrap.appendChild(dot);
      }
      tdDots.appendChild(dotsWrap);
      tr.appendChild(tdDots);

      // Actions column
      const tdActions = document.createElement('td');
      tdActions.className = 'table-actions-cell ds-table__td ds-table__cell--numeric';
      tdActions.setAttribute('data-label', 'Actions');
      const viewBtn = document.createElement('button');
      viewBtn.type = 'button';
      viewBtn.className = 'btn btn--small btn--ghost filter-person-btn ds-btn ds-btn--sm ds-btn--secondary';
      viewBtn.textContent = 'Timeline';
      viewBtn.setAttribute('aria-label', `View chronological presence timeline for ${p.name}`);
      viewBtn.addEventListener('click', () => {
        if (presencePersonSelect) presencePersonSelect.value = p.person_id;
        currentFilteredPersonId = p.person_id;
        fetchPresence(p.person_id);
      });
      tdActions.appendChild(viewBtn);
      tr.appendChild(tdActions);

      presenceTableBody.appendChild(tr);
    });
  }

  function renderIndividualPresence(data) {
    if (!data.person || !presenceTableBody) return;
    const person = data.person;
    const sightings = data.recent_sightings || [];

    if (presenceDetailBanner) {
      presenceDetailBanner.hidden = false;
      if (presenceDetailName) presenceDetailName.textContent = person.name;
      if (presenceDetailDesc) {
        presenceDetailDesc.textContent = `${person.name} was last seen ${person.last_seen_relative}. Sighted ${person.appearances_today} time(s) today across ${person.total_appearances} all-time events.`;
      }
      if (exportIndividualCsvBtn) {
        exportIndividualCsvBtn.href = `/api/analytics/presence/export?person_id=${person.id}`;
      }
    }

    presenceTableBody.innerHTML = '';

    if (sightings.length === 0) {
      if (presenceEmptyState) presenceEmptyState.hidden = false;
      return;
    }
    if (presenceEmptyState) presenceEmptyState.hidden = true;

    sightings.forEach((s) => {
      const tr = document.createElement('tr');
      tr.className = 'ds-table__row';

      // Snapshot / Thumbnail
      const tdThumb = document.createElement('td');
      tdThumb.className = 'ds-table__td';
      tdThumb.setAttribute('data-label', 'Snapshot');
      if (s.has_thumbnail && s.thumbnail) {
        const img = document.createElement('img');
        img.src = s.thumbnail;
        img.alt = 'Face snapshot';
        img.className = 'table-sighting-thumb';
        tdThumb.appendChild(img);
      } else {
        const placeholder = document.createElement('span');
        placeholder.textContent = person.name;
        tdThumb.appendChild(placeholder);
      }
      tr.appendChild(tdThumb);

      // Status
      const tdStatus = document.createElement('td');
      tdStatus.className = 'ds-table__td';
      tdStatus.setAttribute('data-label', 'Match');
      const matchBadge = document.createElement('span');
      matchBadge.className = 'badge badge--success ds-badge ds-badge--success';
      matchBadge.textContent = `${Math.round((s.confidence || 0) * 100)}% Match`;
      tdStatus.appendChild(matchBadge);
      tr.appendChild(tdStatus);

      // Observed Expression
      const tdExpr = document.createElement('td');
      tdExpr.className = 'ds-table__td';
      tdExpr.setAttribute('data-label', 'Observed Expression');
      const exprBadge = document.createElement('span');
      exprBadge.className = 'badge badge--neutral ds-badge ds-badge--neutral';
      exprBadge.textContent = (s.expression || 'neutral').toUpperCase();
      tdExpr.appendChild(exprBadge);
      tr.appendChild(tdExpr);

      // Event Sighting Timestamp
      const tdTime = document.createElement('td');
      tdTime.className = 'ds-table__td';
      tdTime.setAttribute('data-label', 'Timestamp');
      tdTime.textContent = s.timestamp ? s.timestamp.replace('T', ' ') : '--';
      tr.appendChild(tdTime);

      // Relative Time
      const tdRel = document.createElement('td');
      tdRel.className = 'ds-table__td ds-meta';
      tdRel.setAttribute('data-label', 'Relative Time');
      tdRel.textContent = s.timestamp_relative || '--';
      tr.appendChild(tdRel);

      // Hourly dots
      const tdDots = document.createElement('td');
      tdDots.className = 'ds-table__td';
      tdDots.setAttribute('data-label', 'Hourly');
      tdDots.textContent = '--';
      tr.appendChild(tdDots);

      // Empty action
      const tdEmpty = document.createElement('td');
      tdEmpty.className = 'ds-table__td ds-table__cell--numeric';
      tdEmpty.setAttribute('data-label', 'Actions');
      tdEmpty.textContent = '';
      tr.appendChild(tdEmpty);

      presenceTableBody.appendChild(tr);
    });
  }

  // ---------------------------------------------------------------------------
  // Event Listeners & Initialization
  // ---------------------------------------------------------------------------
  if (refreshBtn) {
    refreshBtn.addEventListener('click', () => {
      clearError();
      fetchDailyMetrics(true);
      fetchExpressionDistribution(currentRange);
      fetchLatencyTrends();
      fetchPresence(currentFilteredPersonId);
    });
  }

  rangeBtns.forEach((btn) => {
    btn.addEventListener('click', () => {
      rangeBtns.forEach((b) => {
        b.classList.remove('is-active', 'btn--primary');
        b.classList.add('btn--ghost');
      });
      btn.classList.add('is-active', 'btn--primary');
      btn.classList.remove('btn--ghost');
      currentRange = btn.getAttribute('data-range') || '7d';
      fetchExpressionDistribution(currentRange);
    });
  });

  if (presencePersonSelect) {
    presencePersonSelect.addEventListener('change', () => {
      const pid = presencePersonSelect.value;
      currentFilteredPersonId = pid ? parseInt(pid, 10) : null;
      fetchPresence(currentFilteredPersonId);
    });
  }

  if (clearPersonFilterBtn) {
    clearPersonFilterBtn.addEventListener('click', () => {
      if (presencePersonSelect) presencePersonSelect.value = '';
      currentFilteredPersonId = null;
      fetchPresence(null);
    });
  }

  if (presenceSearchInput) {
    presenceSearchInput.addEventListener('input', () => {
      const q = presenceSearchInput.value.toLowerCase().trim();
      if (!currentFilteredPersonId && allPersonsPresence.length > 0) {
        const filtered = allPersonsPresence.filter((p) => p.name.toLowerCase().includes(q));
        renderPresenceTable(filtered);
      }
    });
  }

  const exportAllPresenceBtn = document.getElementById('export-all-presence-btn');
  if (exportAllPresenceBtn) {
    exportAllPresenceBtn.addEventListener('click', () => {
      if (window.AIToast && typeof window.AIToast.success === 'function') {
        window.AIToast.success('Export Started', 'Presence log CSV download has started.');
      }
    });
  }

  if (exportIndividualCsvBtn) {
    exportIndividualCsvBtn.addEventListener('click', () => {
      if (window.AIToast && typeof window.AIToast.success === 'function') {
        window.AIToast.success('Export Started', 'Individual presence history CSV download has started.');
      }
    });
  }

  // Initial Data Load
  fetchDailyMetrics();
  fetchExpressionDistribution(currentRange);
  fetchLatencyTrends();
  fetchPresence();

  // Periodic Polling for real-time latency trends and fresh metrics (every 10s)
  let pollInterval = setInterval(() => {
    if (!document.hidden) {
      fetchLatencyTrends();
    }
  }, 10000);

  function stopPolling() {
    if (pollInterval) {
      clearInterval(pollInterval);
      pollInterval = null;
    }
  }

  window.addEventListener('pagehide', stopPolling);
  window.addEventListener('beforeunload', stopPolling);
})();

