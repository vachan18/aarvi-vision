/**
 * dashboard.js - AARVI overview.
 *
 * Reads existing endpoints only (no new API): /api/analytics/metrics,
 * /api/persons, /api/history/stats, /api/history, /api/health and
 * /api/diagnostics. Every number shown comes from the server; when a request
 * fails the affected area says so instead of showing a made-up value.
 * DOM is built with textContent / createElement (no HTML from data).
 */
(function () {
  'use strict';

  var SPRITE = '/static/icons/lucide-sprite.svg';

  function $(id) { return document.getElementById(id); }

  function getJSON(url) {
    return fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(function (r) {
        if (!r.ok) throw new Error(url + ' returned ' + r.status);
        return r.json();
      });
  }

  function icon(name, cls) {
    var ns = 'http://www.w3.org/2000/svg';
    var svg = document.createElementNS(ns, 'svg');
    svg.setAttribute('class', 'icon' + (cls ? ' ' + cls : ''));
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('focusable', 'false');
    var use = document.createElementNS(ns, 'use');
    use.setAttribute('href', SPRITE + '#i-' + name);
    svg.appendChild(use);
    return svg;
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function fmt(n) {
    return typeof n === 'number' && isFinite(n) ? n.toLocaleString() : '—';
  }

  function relativeTime(iso) {
    var t = Date.parse(iso);
    if (isNaN(t)) return '';
    var s = Math.round((Date.now() - t) / 1000);
    if (s < 45) return 'just now';
    var m = Math.round(s / 60);
    if (m < 60) return m + ' min ago';
    var h = Math.round(m / 60);
    if (h < 24) return h + ' h ago';
    var d = Math.round(h / 24);
    if (d < 7) return d + (d === 1 ? ' day ago' : ' days ago');
    return new Date(t).toLocaleDateString();
  }

  var failures = [];
  function fail(area, err) {
    failures.push(area);
    if (window.console) console.warn('Dashboard: ' + area + ' unavailable', err);
    $('dashboard-error').hidden = false;
    $('dashboard-error-text').textContent = 'Some dashboard data could not be loaded: ' + failures.join(', ') + '.';
  }

  // ---- Header date ---------------------------------------------------------
  try {
    $('dashboard-date').textContent = new Date().toLocaleDateString(undefined, {
      weekday: 'long', day: 'numeric', month: 'long'
    });
  } catch (e) { /* keep "Overview" */ }

  // ---- Metrics ---------------------------------------------------------------
  var metricsDone = 0;
  function metricLoaded() {
    metricsDone += 1;
    if (metricsDone >= 3) $('dashboard-metrics').setAttribute('aria-busy', 'false');
  }

  getJSON('/api/analytics/metrics').then(function (d) {
    var today = d.today || {};
    $('dash-today').textContent = fmt(today.total_recognitions);
    var change = d.change_vs_yesterday && d.change_vs_yesterday.total_recognitions_pct;
    var yesterday = d.yesterday && d.yesterday.total_recognitions;
    $('dash-today-meta').textContent = typeof yesterday === 'number'
      ? fmt(yesterday) + ' yesterday' + (typeof change === 'number' && yesterday > 0 ? ' (' + (change > 0 ? '+' : '') + Math.round(change) + '%)' : '')
      : 'No comparison available';
    if (today.confidence_count > 0) {
      $('dash-confidence').textContent = Math.round(today.avg_confidence_pct) + '%';
      $('dash-confidence-meta').textContent = 'Across ' + fmt(today.confidence_count) + ' scored recognitions today';
    } else {
      $('dash-confidence').textContent = '—';
      $('dash-confidence-meta').textContent = 'No scored recognitions today';
    }
  }).catch(function (e) {
    $('dash-today-meta').textContent = 'Unavailable';
    $('dash-confidence-meta').textContent = 'Unavailable';
    fail('today’s metrics', e);
  }).then(metricLoaded);

  getJSON('/api/persons').then(function (d) {
    $('dash-people').textContent = fmt(typeof d.count === 'number' ? d.count : (d.persons || []).length);
  }).catch(function (e) { fail('registered people', e); }).then(metricLoaded);

  getJSON('/api/history/stats').then(function (d) {
    var s = d.stats || {};
    $('dash-known').textContent = fmt(s.recognized_count);
    $('dash-unknown').textContent = fmt(s.unknown_count);
    $('dash-known-meta').textContent = fmt(s.total_logs) + ' recorded sightings in total';
  }).catch(function (e) {
    $('dash-known-meta').textContent = 'Unavailable';
    fail('known vs unknown totals', e);
  }).then(metricLoaded);

  // ---- Activity + last sighting ---------------------------------------------
  function renderSighting(log, compact) {
    var known = log.person_id !== null && log.person_id !== undefined;
    var item = el(compact ? 'div' : 'li', compact ? 'sighting' : 'activity-item');
    var thumb = el('span', 'activity-thumb' + (known ? '' : ' activity-thumb--unknown'));
    var fallbackIcon = function () { return icon(known ? 'user' : 'user-x', 'icon--sm'); };
    // Thumbnails are encrypted at rest and served by the API ([H7] #81).
    if (log.thumbnail_url && /^\/api\/history\/\d+\/thumbnail$/.test(log.thumbnail_url)) {
      var img = document.createElement('img');
      img.src = log.thumbnail_url;
      img.alt = '';
      img.loading = 'lazy';
      img.addEventListener('error', function () { img.replaceWith(fallbackIcon()); }, { once: true });
      thumb.appendChild(img);
    } else {
      thumb.appendChild(fallbackIcon());
    }
    item.appendChild(thumb);

    var body = el('span', 'activity-body');
    var name = el('span', 'activity-name', known ? (log.person_name || 'Registered person') : 'Not recognized');
    body.appendChild(name);
    var meta = el('span', 'activity-meta');
    var time = el('time', null, relativeTime(log.timestamp));
    time.setAttribute('datetime', log.timestamp || '');
    meta.appendChild(time);
    if (log.expression) meta.appendChild(document.createTextNode(' · ' + log.expression.charAt(0).toUpperCase() + log.expression.slice(1)));
    body.appendChild(meta);
    item.appendChild(body);

    var badge = el('span', 'badge badge--sm ' + (known ? 'badge--success' : 'badge--warning'), known ? 'Known' : 'Unknown');
    item.appendChild(badge);
    return item;
  }

  getJSON('/api/history?limit=6').then(function (d) {
    var logs = d.logs || [];
    var list = $('dash-activity');
    list.textContent = '';
    list.setAttribute('aria-busy', 'false');
    var last = $('dash-last-sighting');
    last.textContent = '';
    if (!logs.length) {
      list.hidden = true;
      $('dash-activity-empty').hidden = false;
      last.appendChild(el('span', 'muted', 'No sightings recorded yet.'));
      return;
    }
    logs.forEach(function (log) { list.appendChild(renderSighting(log, false)); });
    last.appendChild(renderSighting(logs[0], true));
  }).catch(function (e) {
    var list = $('dash-activity');
    list.textContent = '';
    list.setAttribute('aria-busy', 'false');
    list.appendChild(el('li', 'activity-item muted', 'Recent activity could not be loaded.'));
    $('dash-last-sighting').textContent = 'Unavailable';
    fail('recent activity', e);
  });

  // ---- Capabilities + system health -----------------------------------------
  var CAPABILITY_LABELS = {
    camera_preview: 'Camera preview',
    face_detection: 'Face detection',
    face_recognition: 'Face recognition',
    expression_analysis: 'Expression estimates',
    speech_feedback: 'Voice feedback',
    database: 'Local database'
  };

  function healthRow(label, ok, detail) {
    var li = el('li', 'health-item');
    var state = el('span', 'health-item__state ' + (ok ? 'is-ok' : 'is-down'));
    state.appendChild(icon(ok ? 'circle-check' : 'alert-triangle', 'icon--sm'));
    state.appendChild(el('span', 'visually-hidden', ok ? 'OK: ' : 'Problem: '));
    li.appendChild(state);
    var text = el('span', 'health-item__text');
    text.appendChild(el('span', 'health-item__label', label));
    if (detail) text.appendChild(el('span', 'health-item__detail', detail));
    li.appendChild(text);
    return li;
  }

  getJSON('/api/health').then(function (d) {
    var caps = d.capabilities || {};
    var list = $('dash-capabilities');
    list.textContent = '';
    Object.keys(CAPABILITY_LABELS).forEach(function (key) {
      if (!(key in caps)) return;
      var li = el('li', 'capability' + (caps[key] ? '' : ' capability--off'));
      li.appendChild(icon(caps[key] ? 'check' : 'x', 'icon--sm'));
      li.appendChild(document.createTextNode(CAPABILITY_LABELS[key]));
      if (!caps[key]) li.appendChild(el('span', 'visually-hidden', ' (unavailable)'));
      list.appendChild(li);
    });
    if (d.version) $('dash-version').textContent = 'Version ' + d.version;
  }).catch(function (e) {
    $('dash-capabilities').textContent = '';
    $('dash-capabilities').appendChild(el('li', 'muted', 'Capabilities unavailable.'));
    fail('server status', e);
  });

  getJSON('/api/diagnostics').then(function (d) {
    var list = $('dash-health');
    list.textContent = '';
    list.setAttribute('aria-busy', 'false');
    var models = d.models || {};
    var rows = [];
    function model(key, label) {
      var m = models[key];
      if (!m) return;
      rows.push([label, !!m.loaded, (m.name || '') + (m.loaded ? ' loaded' : ' not loaded')]);
    }
    model('face_detector', 'Face detection model');
    model('face_recognizer', 'Face recognition model');
    model('expression_classifier', 'Expression model');
    rows.push(['API', d.status === 'ok', 'Responding']);
    if (models.face_recognizer && models.face_recognizer.needs_reindexing) {
      rows.push(['Stored face data', false, 'Needs re-indexing (see System health)']);
    }
    var allOk = rows.every(function (r) { return r[1]; });
    rows.forEach(function (r) { list.appendChild(healthRow(r[0], r[1], r[2])); });
    var badge = $('dash-health-badge');
    badge.className = 'badge ' + (allOk ? 'badge--success' : 'badge--warning');
    badge.textContent = allOk ? 'All systems ready' : 'Needs attention';
  }).catch(function (e) {
    var list = $('dash-health');
    list.textContent = '';
    list.setAttribute('aria-busy', 'false');
    list.appendChild(healthRow('System diagnostics', false, 'Could not be reached'));
    var badge = $('dash-health-badge');
    badge.className = 'badge badge--danger';
    badge.textContent = 'Unavailable';
    fail('system health', e);
  });
})();
