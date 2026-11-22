/**
 * analytics_trends.js - recognition trend (last 14 days) and known vs
 * unknown split for the Analytics page.
 *
 * Uses existing endpoints only: /api/history (date-filtered, max 500 events
 * per request, as enforced by the API) and /api/history/stats. Charts use a
 * zero baseline, direct labels and a visually hidden data table so the same
 * numbers are available to screen readers. If more than 500 events fall in
 * the window, the chart says it shows the most recent 500.
 */
(function () {
  'use strict';

  var DAYS = 14;
  var LIMIT = 500;
  var NS = 'http://www.w3.org/2000/svg';

  function $(id) { return document.getElementById(id); }
  function svg(tag, attrs) {
    var n = document.createElementNS(NS, tag);
    Object.keys(attrs || {}).forEach(function (k) { n.setAttribute(k, attrs[k]); });
    return n;
  }
  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function pad(n) { return (n < 10 ? '0' : '') + n; }
  function isoDay(d) { return d.getFullYear() + '-' + pad(d.getMonth() + 1) + '-' + pad(d.getDate()); }
  function getJSON(url) {
    return fetch(url, { credentials: 'same-origin', headers: { Accept: 'application/json' } }).then(function (r) {
      if (!r.ok) throw new Error(url + ' returned ' + r.status);
      return r.json();
    });
  }

  function niceMax(v) {
    if (v <= 4) return 4;
    var mag = Math.pow(10, Math.floor(Math.log10(v)));
    var steps = [1, 2, 2.5, 5, 10];
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] * mag >= v) return steps[i] * mag;
    }
    return 10 * mag;
  }

  // ---- 14-day trend -----------------------------------------------------------
  function renderTrend(days, total, shown) {
    var host = $('trend-chart');
    host.textContent = '';
    host.setAttribute('aria-busy', 'false');

    var max = 0;
    var sum = 0;
    days.forEach(function (d) { max = Math.max(max, d.known + d.unknown); sum += d.known + d.unknown; });

    if (!sum) {
      var empty = el('div', 'empty empty--compact');
      empty.appendChild(el('p', 'empty__title', 'No sightings in the last 14 days'));
      empty.appendChild(el('p', 'empty__text', 'Recognitions from Live Vision will appear here day by day.'));
      host.appendChild(empty);
      return;
    }

    var top = niceMax(max);
    var W = 560, H = 220, L = 32, R = 8, T = 12, B = 28;
    var plotW = W - L - R, plotH = H - T - B;
    var bw = plotW / days.length;
    var chart = svg('svg', {
      viewBox: '0 0 ' + W + ' ' + H,
      class: 'trend-svg',
      role: 'img',
      'aria-label': 'Sightings per day over the last 14 days: ' + sum + ' in total. Full numbers are in the table that follows.'
    });

    [0, 0.5, 1].forEach(function (f) {
      var y = T + plotH - f * plotH;
      chart.appendChild(svg('line', { x1: L, x2: W - R, y1: y, y2: y, class: 'trend-grid' }));
      var t = svg('text', { x: L - 6, y: y + 4, 'text-anchor': 'end', class: 'trend-axis' });
      t.textContent = String(Math.round(top * f));
      chart.appendChild(t);
    });

    days.forEach(function (d, i) {
      var x = L + i * bw + bw * 0.18;
      var w = bw * 0.64;
      var kh = (d.known / top) * plotH;
      var uh = (d.unknown / top) * plotH;
      var base = T + plotH;
      if (d.unknown) chart.appendChild(svg('rect', { x: x, y: base - uh, width: w, height: uh, rx: 2, class: 'trend-bar trend-bar--unknown' }));
      if (d.known) chart.appendChild(svg('rect', { x: x, y: base - uh - kh, width: w, height: kh, rx: 2, class: 'trend-bar trend-bar--known' }));
      if (i % 2 === 0 || days.length <= 7) {
        var lbl = svg('text', { x: x + w / 2, y: H - 8, 'text-anchor': 'middle', class: 'trend-axis' });
        lbl.textContent = d.label;
        chart.appendChild(lbl);
      }
      var n = d.known + d.unknown;
      if (n && n === max) {
        var v = svg('text', { x: x + w / 2, y: base - uh - kh - 5, 'text-anchor': 'middle', class: 'trend-value' });
        v.textContent = String(n);
        chart.appendChild(v);
      }
    });
    host.appendChild(chart);

    // Tables ignore width:1px, so a visually hidden <table> still widens the page on
    // phones. Hide a wrapper instead; the table keeps its semantics for screen readers.
    var tableWrap = el('div', 'visually-hidden');
    var table = el('table');
    var cap = el('caption', null, 'Sightings per day, last 14 days');
    table.appendChild(cap);
    var head = el('tr');
    ['Day', 'Recognized', 'Not recognized'].forEach(function (h) {
      var th = el('th', null, h); th.scope = 'col'; head.appendChild(th);
    });
    var thead = el('thead'); thead.appendChild(head); table.appendChild(thead);
    var tbody = el('tbody');
    days.forEach(function (d) {
      var tr = el('tr');
      var th = el('th', null, d.full); th.scope = 'row'; tr.appendChild(th);
      tr.appendChild(el('td', null, String(d.known)));
      tr.appendChild(el('td', null, String(d.unknown)));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    tableWrap.appendChild(table);
    host.appendChild(tableWrap);

    if (total > shown) {
      var note = $('trend-note');
      note.hidden = false;
      note.textContent = 'Showing the most recent ' + shown + ' of ' + total + ' sightings in this period.';
    }
  }

  function loadTrend() {
    var today = new Date();
    var start = new Date(today.getFullYear(), today.getMonth(), today.getDate() - (DAYS - 1));
    var days = [];
    var index = {};
    for (var i = 0; i < DAYS; i++) {
      var d = new Date(start.getFullYear(), start.getMonth(), start.getDate() + i);
      var key = isoDay(d);
      index[key] = days.length;
      days.push({
        key: key, known: 0, unknown: 0,
        label: d.toLocaleDateString(undefined, { day: 'numeric', month: 'short' }),
        full: d.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })
      });
    }
    var url = '/api/history?limit=' + LIMIT + '&start_date=' + isoDay(start) + '&end_date=' + isoDay(today);
    return getJSON(url).then(function (data) {
      var logs = data.logs || [];
      logs.forEach(function (log) {
        var t = new Date(log.timestamp);
        if (isNaN(t)) return;
        var k = index[isoDay(t)];
        if (k === undefined) return;
        if (log.person_id !== null && log.person_id !== undefined) days[k].known += 1;
        else days[k].unknown += 1;
      });
      renderTrend(days, typeof data.total === 'number' ? data.total : logs.length, logs.length);
    }).catch(function (e) {
      var host = $('trend-chart');
      host.textContent = '';
      host.setAttribute('aria-busy', 'false');
      host.appendChild(el('p', 'muted', 'The recognition trend could not be loaded.'));
      if (window.console) console.warn('Trend unavailable', e);
    });
  }

  // ---- Known vs unknown ---------------------------------------------------------
  function loadSplit() {
    return getJSON('/api/history/stats').then(function (data) {
      var s = data.stats || {};
      var known = s.recognized_count || 0;
      var unknown = s.unknown_count || 0;
      var total = known + unknown;
      $('split-total').textContent = total.toLocaleString();
      $('split-known').textContent = known.toLocaleString();
      $('split-unknown').textContent = unknown.toLocaleString();
      var kp = total ? Math.round((known / total) * 100) : 0;
      var up = total ? 100 - kp : 0;
      $('split-known-pct').textContent = total ? '(' + kp + '%)' : '';
      $('split-unknown-pct').textContent = total ? '(' + up + '%)' : '';
      $('split-bar-known').style.width = (total ? (known / total) * 100 : 0) + '%';
      $('split-bar-unknown').style.width = (total ? (unknown / total) * 100 : 0) + '%';
      $('split-bar').setAttribute('aria-label', total
        ? known + ' recognized (' + kp + '%) and ' + unknown + ' not recognized (' + up + '%)'
        : 'No sightings recorded yet');
      $('split-bar').classList.toggle('is-empty', !total);
      $('split-chart').setAttribute('aria-busy', 'false');
    }).catch(function (e) {
      $('split-total').textContent = '—';
      $('split-bar').setAttribute('aria-label', 'Known and unknown totals could not be loaded');
      $('split-chart').setAttribute('aria-busy', 'false');
      if (window.console) console.warn('Split unavailable', e);
    });
  }

  function loadAll() { loadTrend(); loadSplit(); }
  loadAll();

  var refresh = $('refresh-analytics-btn');
  if (refresh) refresh.addEventListener('click', loadAll);
})();
