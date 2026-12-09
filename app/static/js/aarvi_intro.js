/**
 * aarvi_intro.js - Cinematic first-visit brand intro for AARVI.
 *
 * Decorative only. The face is a procedurally generated, abstract particle
 * figure: no camera access, no recognition, no network requests, no images.
 *
 * - Canvas 2D renderer driven by one deterministic timeline (seeded PRNG).
 * - Plays once on the first visit to the dashboard; replay via any element
 *   with [data-aarvi-intro-replay] or window.AarviIntro.play().
 * - Skip: button, Escape, any key, or a click. Tabbing away also ends it, so
 *   focus is never trapped.
 * - prefers-reduced-motion / Save-Data / no canvas: short static brand card.
 * - Pauses while the tab is hidden, adapts particle count and pixel ratio to
 *   the device, and halves draw density if frames run slow.
 * - CSP-safe: no inline style attributes, no eval, static markup only.
 */
(function () {
  'use strict';

  var STORAGE_KEY = 'ai_person_intro_seen';
  var EXIT_AT = 5.55;          // seconds: overlay starts fading out
  var EXIT_MS = 450;           // matches .aarvi-intro transition
  var SKIP_MS = 220;           // matches .aarvi-intro.is-skipping
  var STATIC_HOLD_MS = 1400;   // reduced-motion brand card
  var SAFETY_MS = 10000;       // never leave the overlay up longer than this

  var CYAN = '56,221,242';
  var TEAL = '40,199,193';

  var state = null;            // non-null while the intro is on screen

  // ---------------------------------------------------------------- helpers
  function clamp01(v) { return v < 0 ? 0 : v > 1 ? 1 : v; }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function smooth(a, b, t) { var x = clamp01((t - a) / (b - a)); return x * x * (3 - 2 * x); }
  function easeInOutCubic(x) { return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; }
  function easeOutCubic(x) { return 1 - Math.pow(1 - x, 3); }
  function easeInOutSine(x) { return -(Math.cos(Math.PI * x) - 1) / 2; }
  function bez(a, b, c, d, t) {
    var m = 1 - t;
    return m * m * m * a + 3 * m * m * t * b + 3 * m * t * t * c + t * t * t * d;
  }
  function mulberry32(seed) {
    return function () {
      seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
      var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
      t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
      return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
  }

  function storageGet() {
    try { return window.localStorage.getItem(STORAGE_KEY); } catch (e) { return null; }
  }
  function storageSet() {
    try { window.localStorage.setItem(STORAGE_KEY, 'true'); } catch (e) { /* private mode */ }
  }

  // OS setting or the in-app "Reduce motion" preference (Voice & Accessibility).
  function prefersReducedMotion() {
    return document.documentElement.getAttribute('data-motion') === 'reduce' ||
      !!(window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches);
  }

  function deviceTier() {
    var w = window.innerWidth || 1024;
    var cores = navigator.hardwareConcurrency || 4;
    var mem = navigator.deviceMemory || 4;
    var conn = navigator.connection;
    if (conn && conn.saveData) return 'static';
    var tier = w < 640 ? 'mobile' : w < 1024 ? 'tablet' : 'desktop';
    if (cores <= 2 || mem <= 2) return 'low';
    return tier;
  }

  // ------------------------------------------------------- face geometry
  // Units: face half-width ~0.82, half-height ~1.25, +y is down, +z toward viewer.
  function headHalfWidth(y) {
    var ny = y / 1.25;
    if (ny <= -1 || ny >= 1) return 0;
    var taper = ny > 0 ? 1 - 0.38 * ny * ny : 1 - 0.06 * ny * ny;
    return Math.sqrt(1 - ny * ny) * 0.82 * taper;
  }

  function headOutline(t) {
    var a = t * Math.PI * 2;
    var y = -Math.cos(a) * 1.25;
    var ny = y / 1.25;
    var taper = ny > 0 ? 1 - 0.38 * ny * ny : 1 - 0.06 * ny * ny;
    return [Math.sin(a) * 0.82 * taper, y];
  }

  function catmull(pts) {
    var n = pts.length - 1;
    return function (t) {
      var f = t * n;
      var i = Math.min(Math.floor(f), n - 1);
      var u = f - i, u2 = u * u, u3 = u2 * u;
      var p0 = pts[Math.max(i - 1, 0)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(i + 2, n)];
      function axis(k) {
        return 0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * u +
          (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * u2 +
          (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * u3);
      }
      return [axis(0), axis(1)];
    };
  }

  function circle(cx, cy, r) {
    return function (t) { var a = t * Math.PI * 2; return [cx + r * Math.cos(a), cy + r * Math.sin(a)]; };
  }

  function curveLength(fn) {
    var len = 0, prev = fn(0);
    for (var k = 1; k <= 48; k++) {
      var p = fn(k / 48);
      len += Math.hypot(p[0] - prev[0], p[1] - prev[1]);
      prev = p;
    }
    return len;
  }

  function faceDepth(x, y) {
    var base = 0.5 * Math.sqrt(Math.max(0, 1 - (x / 0.9) * (x / 0.9) - (y / 1.4) * (y / 1.4)));
    var nose = 0.28 * Math.exp(-(x * x) / 0.012 - ((y - 0.2) * (y - 0.2)) / 0.09);
    var ax = Math.abs(x) - 0.33;
    var socket = -0.05 * Math.exp(-(ax * ax) / 0.01 - ((y + 0.18) * (y + 0.18)) / 0.006);
    var lips = 0.05 * Math.exp(-(x * x) / 0.05 - ((y - 0.62) * (y - 0.62)) / 0.01);
    return base + nose + socket + lips;
  }

  function buildFeatures(simple) {
    var f = [
      { fn: headOutline, mirror: false, w: 1 },
      { fn: catmull([[-0.6, -0.36], [-0.48, -0.44], [-0.3, -0.47], [-0.14, -0.42]]), mirror: true, w: 0.9 },
      { fn: catmull([[-0.5, -0.17], [-0.42, -0.23], [-0.32, -0.25], [-0.22, -0.22], [-0.16, -0.17]]), mirror: true, w: 1 },
      { fn: catmull([[-0.5, -0.17], [-0.41, -0.13], [-0.31, -0.12], [-0.22, -0.14], [-0.16, -0.17]]), mirror: true, w: 1 },
      { fn: circle(-0.33, -0.18, 0.05), mirror: true, w: 1 },
      { fn: catmull([[-0.08, -0.14], [-0.075, 0.02], [-0.09, 0.17]]), mirror: true, w: 0.7 },
      { fn: catmull([[0, 0.34], [-0.06, 0.345], [-0.13, 0.31], [-0.155, 0.255], [-0.12, 0.2]]), mirror: true, w: 1 },
      { fn: catmull([[0, 0.565], [-0.05, 0.535], [-0.12, 0.55], [-0.2, 0.575], [-0.28, 0.6]]), mirror: true, w: 1 },
      { fn: catmull([[0, 0.6], [-0.14, 0.598], [-0.28, 0.6]]), mirror: true, w: 0.8 },
      { fn: catmull([[0, 0.69], [-0.12, 0.675], [-0.22, 0.645], [-0.28, 0.6]]), mirror: true, w: 1 },
      { fn: catmull([[0, 0.98], [-0.12, 0.965], [-0.2, 0.93]]), mirror: true, w: 0.7 }
    ];
    if (!simple) {
      f.push({ fn: catmull([[-0.66, -0.02], [-0.6, 0.18], [-0.5, 0.36]]), mirror: true, w: 0.55 });
      f.push({ fn: catmull([[-0.17, 0.3], [-0.24, 0.42], [-0.3, 0.55]]), mirror: true, w: 0.45 });
    }
    return f;
  }

  function buildLandmarks() {
    var centre = [[0, -0.92], [0, -0.15], [0, 0.33], [0, 0.54], [0, 0.69], [0, 1.0]];
    var side = [
      [-0.72, -0.55], [-0.58, -0.37], [-0.31, -0.47], [-0.15, -0.42],
      [-0.5, -0.17], [-0.16, -0.17], [-0.33, -0.25], [-0.33, -0.12], [-0.33, -0.18],
      [-0.15, 0.26], [-0.29, 0.6], [-0.64, 0.0], [-0.6, 0.62], [-0.35, 0.92]
    ];
    var pts = centre.slice();
    side.forEach(function (p) { pts.push(p); pts.push([-p[0], p[1]]); });
    // indices for tracking reticles: left iris, right iris, nose tip, mouth
    var irisL = centre.length + 8 * 2, irisR = irisL + 1;
    return { pts: pts, reticles: [irisL, irisR, 2, 3] };
  }

  function buildEdges(pts, k) {
    var seen = {}, edges = [];
    for (var i = 0; i < pts.length; i++) {
      var d = [];
      for (var j = 0; j < pts.length; j++) {
        if (i !== j) d.push([Math.hypot(pts[i][0] - pts[j][0], pts[i][1] - pts[j][1]), j]);
      }
      d.sort(function (a, b) { return a[0] - b[0]; });
      for (var m = 0; m < k; m++) {
        var a = Math.min(i, d[m][1]), b = Math.max(i, d[m][1]);
        if (!seen[a + '_' + b]) { seen[a + '_' + b] = 1; edges.push(a, b); }
      }
    }
    return edges;
  }

  // Normalised AARVI mark geometry (aarvi-mark.svg viewBox 512, centre 256): the A ribbon
  // (left leg, arc over the apex, right leg; 78 wide) and five soundwave bars.
  var RIBBON = [
    { x0: 78, y0: 367, x1: 198.9, y1: 182.9 },
    { cx: 256, cy: 220.4, r: 68.3, a0: Math.atan2(182.9 - 220.4, 198.9 - 256), a1: Math.atan2(182.9 - 220.4, 313.1 - 256) },
    { x0: 313.1, y0: 182.9, x1: 434, y1: 367 }
  ];
  var BARS = [[185, 335, 370], [220, 311, 392], [256, 281, 421], [292, 311, 392], [327, 335, 370]];

  function segmentLength(g) {
    if (g.r) return g.r * Math.abs(g.a1 - g.a0 + (g.a1 < g.a0 ? Math.PI * 2 : 0));
    return Math.hypot(g.x1 - g.x0, g.y1 - g.y0);
  }

  // A point on the ribbon centre line at distance u (0..1 of its length), offset across it by w.
  function ribbonPoint(u, w) {
    var total = 0, i;
    for (i = 0; i < RIBBON.length; i++) total += segmentLength(RIBBON[i]);
    var d = u * total;
    for (i = 0; i < RIBBON.length; i++) {
      var g = RIBBON[i], len = segmentLength(g);
      if (d <= len || i === RIBBON.length - 1) {
        var f = Math.min(1, d / len);
        if (g.r) {
          var sweep = g.a1 - g.a0 + (g.a1 < g.a0 ? Math.PI * 2 : 0), a = g.a0 + sweep * f;
          var rr = g.r + w;
          return [g.cx + Math.cos(a) * rr, g.cy + Math.sin(a) * rr];
        }
        var dx = (g.x1 - g.x0) / len, dy = (g.y1 - g.y0) / len;
        return [g.x0 + dx * d + dy * w, g.y0 + dy * d - dx * w];
      }
      d -= len;
    }
    return [256, 256];
  }

  function markTargets(n, rng) {
    var out = [];
    var nRibbon = Math.round(n * 0.62), nBars = Math.round(n * 0.26), nHalo = n - nRibbon - nBars;
    for (var i = 0; i < nRibbon; i++) {
      var p = ribbonPoint((i + rng()) / nRibbon, (rng() - 0.5) * 70);
      out.push([(p[0] - 256) / 256, (p[1] - 256) / 256, 0]);
    }
    for (i = 0; i < nBars; i++) {
      var bar = BARS[i % BARS.length], y = bar[1] + rng() * (bar[2] - bar[1]);
      out.push([(bar[0] + (rng() - 0.5) * 14 - 256) / 256, (y - 256) / 256, 1]);
    }
    for (i = 0; i < nHalo; i++) {
      var b = rng() * Math.PI * 2, hrad = 0.82 + (rng() - 0.5) * 0.06;
      out.push([Math.cos(b) * hrad, Math.sin(b) * hrad, 2]);
    }
    return out;
  }

  function buildParticles(n, simple, rng) {
    var feats = buildFeatures(simple);
    var total = 0;
    feats.forEach(function (f) { f.len = curveLength(f.fn) * (f.mirror ? 2 : 1); total += f.len; });
    var contourBudget = Math.round(n * (simple ? 0.82 : 0.72));
    var spacing = total / contourBudget;
    var pts = [];
    feats.forEach(function (f) {
      var c = Math.max(3, Math.round(f.len / spacing / (f.mirror ? 2 : 1)));
      for (var j = 0; j < c; j++) {
        var p = f.fn((j + rng() * 0.6) / c);
        var jx = (rng() - 0.5) * 0.012, jy = (rng() - 0.5) * 0.012;
        pts.push([p[0] + jx, p[1] + jy, 0, f.w]);
        if (f.mirror) pts.push([-p[0] - jx, p[1] + jy, 0, f.w]);
      }
    });
    var guard = 0;
    while (pts.length < n && guard++ < n * 20) {
      var y = (rng() * 2 - 1) * 1.2, x = (rng() * 2 - 1) * 0.8;
      if (Math.abs(x) < headHalfWidth(y) * 0.94) pts.push([x, y, 1, 0.5]);
    }
    if (pts.length > n) pts.length = n;
    for (var i = pts.length - 1; i > 0; i--) {
      var k = Math.floor(rng() * (i + 1)), tmp = pts[i]; pts[i] = pts[k]; pts[k] = tmp;
    }
    pts.unshift([0, 0.33, 0, 1]);      // the "first particle" becomes the nose tip
    pts.length = Math.min(pts.length, n);
    n = pts.length;

    var P = {
      n: n,
      fx: new Float32Array(n), fy: new Float32Array(n), fz: new Float32Array(n),
      c1x: new Float32Array(n), c1y: new Float32Array(n), c2x: new Float32Array(n), c2y: new Float32Array(n),
      lx: new Float32Array(n), ly: new Float32Array(n), lk: new Uint8Array(n),
      st: new Float32Array(n), du: new Float32Array(n), ds: new Float32Array(n),
      sw: new Float32Array(n), ph: new Float32Array(n), sz: new Float32Array(n), al: new Float32Array(n),
      kind: new Uint8Array(n)
    };
    var order = [];
    for (i = 0; i < n; i++) {
      var q = pts[i];
      P.fx[i] = q[0]; P.fy[i] = q[1]; P.fz[i] = faceDepth(q[0], q[1]); P.kind[i] = q[2];
      var ca = rng() * Math.PI * 2, cr = 0.25 + rng() * 0.75;
      P.c1x[i] = Math.cos(ca) * cr; P.c1y[i] = Math.sin(ca) * cr;
      P.c2x[i] = (rng() - 0.5) * 0.6; P.c2y[i] = (rng() - 0.5) * 0.6;
      P.st[i] = i === 0 ? 0 : 0.12 + 0.68 * Math.pow(rng(), 0.8);
      P.du[i] = (2.15 - P.st[i]) * (0.85 + 0.15 * rng());
      var rn = Math.min(1, Math.hypot(q[0] / 0.82, q[1] / 1.25));
      P.ds[i] = 3.6 + 0.32 * (1 - rn) + 0.06 * rng();
      P.sw[i] = (rng() < 0.5 ? -1 : 1) * (0.6 + rng() * 0.6);
      P.ph[i] = rng() * Math.PI * 2;
      P.sz[i] = q[2] === 1 ? 0.65 + 0.45 * rng() : 1.0 + 0.8 * rng() * q[3];
      P.al[i] = q[2] === 1 ? 0.16 + 0.16 * rng() : 0.5 + 0.4 * q[3];
      order.push([rn, i]);
    }
    // Inner features flow to the soundwave bars, outer contours to the A and the halo.
    var targets = markTargets(n, rng);
    targets.sort(function (a, b) { return Math.hypot(a[0], a[1]) - Math.hypot(b[0], b[1]); });
    order.sort(function (a, b) { return a[0] - b[0]; });
    for (i = 0; i < n; i++) {
      var idx = order[i][1];
      P.lx[idx] = targets[i][0]; P.ly[idx] = targets[i][1]; P.lk[idx] = targets[i][2];
    }
    return P;
  }

  // ---------------------------------------------------------------- sprites
  function makeSprite(rgb, coreRgb) {
    var c = document.createElement('canvas');
    c.width = c.height = 64;
    var g = c.getContext('2d');
    var grd = g.createRadialGradient(32, 32, 0, 32, 32, 32);
    grd.addColorStop(0, 'rgba(' + coreRgb + ',1)');
    grd.addColorStop(0.16, 'rgba(' + rgb + ',0.9)');
    grd.addColorStop(0.42, 'rgba(' + rgb + ',0.2)');
    grd.addColorStop(1, 'rgba(' + rgb + ',0)');
    g.fillStyle = grd;
    g.fillRect(0, 0, 64, 64);
    return c;
  }

  // ------------------------------------------------------------------- DOM
  var MARK_SVG =
    '<svg class="aarvi-intro__mark" viewBox="0 0 512 512" aria-hidden="true" focusable="false"><defs>' +
    '<linearGradient id="aarvi-intro-front" x1="78" y1="367" x2="296" y2="66" gradientUnits="userSpaceOnUse">' +
    '<stop offset="0" stop-color="#38AEFF"/><stop offset="0.55" stop-color="#7B7BF7"/><stop offset="1" stop-color="#A55CF2"/></linearGradient>' +
    '<linearGradient id="aarvi-intro-back" x1="313.1" y1="182.9" x2="434" y2="367" gradientUnits="userSpaceOnUse">' +
    '<stop offset="0" stop-color="#2E1A8C"/><stop offset="0.3" stop-color="#5B34E0"/><stop offset="1" stop-color="#9A48F5"/></linearGradient>' +
    '<linearGradient id="aarvi-intro-bars" x1="0" y1="281" x2="0" y2="421" gradientUnits="userSpaceOnUse">' +
    '<stop offset="0" stop-color="#FFFFFF"/><stop offset="1" stop-color="#C4B5FD"/></linearGradient></defs>' +
    '<g fill="none" stroke-width="78" stroke-linecap="round">' +
    '<path d="M313.1 182.9L434 367" stroke="url(#aarvi-intro-back)"/>' +
    '<path d="M78 367L198.9 182.9A68.3 68.3 0 0 1 313.1 182.9L320.8 194.6" stroke-linejoin="round" stroke="url(#aarvi-intro-front)"/></g>' +
    '<g fill="url(#aarvi-intro-bars)"><rect x="176" y="335" width="18" height="35" rx="9"/><rect x="211" y="311" width="18" height="81" rx="9"/>' +
    '<rect x="247" y="281" width="18" height="140" rx="9"/><rect x="283" y="311" width="18" height="81" rx="9"/>' +
    '<rect x="318" y="335" width="18" height="35" rx="9"/></g></svg>';

  function buildOverlay() {
    var root = document.createElement('div');
    root.className = 'aarvi-intro';
    root.id = 'aarvi-intro';
    root.setAttribute('role', 'region');
    root.setAttribute('aria-label', 'AARVI introduction');
    root.innerHTML =
      '<canvas class="aarvi-intro__canvas" aria-hidden="true"></canvas>' +
      '<div class="aarvi-intro__hud" aria-hidden="true">' +
      '<span class="aarvi-intro__label aarvi-intro__label--1">VISION ANALYSIS</span>' +
      '<span class="aarvi-intro__label aarvi-intro__label--2">FACIAL LANDMARKS DETECTED</span></div>' +
      '<div class="aarvi-intro__brand">' + MARK_SVG +
      '<p class="aarvi-intro__wordmark"><span class="visually-hidden">AARVI</span>' +
      '<span class="aarvi-intro__letters" aria-hidden="true">' +
      '<span class="aarvi-intro__letter">A</span><span class="aarvi-intro__letter">A</span>' +
      '<span class="aarvi-intro__letter">R</span><span class="aarvi-intro__letter">V</span>' +
      '<span class="aarvi-intro__letter">I</span></span></p>' +
      '<span class="aarvi-intro__accent" aria-hidden="true"></span>' +
      '<p class="aarvi-intro__tagline">Your vision companion</p></div>' +
      '<button type="button" class="aarvi-intro__sound" aria-pressed="false" hidden>' +
      '<svg class="aarvi-intro__sound-icon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">' +
      '<path d="M4 9v6h4l5 4V5L8 9H4z" fill="currentColor"/>' +
      '<path class="aarvi-intro__sound-waves" d="M16 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>' +
      '<path class="aarvi-intro__sound-mute" d="M16.5 9.5l5 5M21.5 9.5l-5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>' +
      '</svg><span class="aarvi-intro__sound-label">Turn sound on</span></button>' +
      '<button type="button" class="aarvi-intro__skip">Skip intro</button>';
    return root;
  }

  // ------------------------------------------------------------------ audio
  // Respects the app's existing preferences: sound effects follow the
  // recognition chimes setting, and the spoken tagline is off in screen
  // reader announcement mode.
  function readAudioPrefs() {
    var prefs = { effects: true, volume: 0.7, voice: true };
    try {
      prefs.effects = window.localStorage.getItem('ai_person_chimes_enabled') !== 'false';
      var v = parseFloat(window.localStorage.getItem('ai_person_chimes_volume'));
      if (!isNaN(v)) prefs.volume = Math.max(0, Math.min(1, v));
      prefs.voice = window.localStorage.getItem('ai_person_audio_mode') !== 'aria';
    } catch (e) { /* storage blocked: defaults */ }
    return prefs;
  }

  // Browsers allow audio only after the viewer has interacted with the page.
  function hasUserActivation() {
    var ua = navigator.userActivation;
    return !!(ua && ua.hasBeenActive);
  }

  function setupAudio(s) {
    if (!window.AarviIntroAudio) return;
    var prefs = readAudioPrefs();
    s.audio = window.AarviIntroAudio.create({ volume: prefs.volume, voice: prefs.voice });
    s.soundBtn = s.root.querySelector('.aarvi-intro__sound');
    s.soundBtn.hidden = false;
    if (prefs.effects && hasUserActivation()) {
      if (s.audio.enable()) syncSoundButton(s);
    }
  }

  function syncSoundButton(s) {
    if (!s.soundBtn) return;
    var on = s.audio.isOn();
    s.soundBtn.setAttribute('aria-pressed', on ? 'true' : 'false');
    s.soundBtn.classList.toggle('is-on', on);
    s.soundBtn.querySelector('.aarvi-intro__sound-label').textContent = on ? 'Turn sound off' : 'Turn sound on';
  }

  function toggleSound() {
    var s = state;
    if (!s || !s.audio) return;
    if (s.audio.isOn()) {
      s.audio.disable();
    } else if (s.audio.enable()) {
      if (s.isStatic) {
        s.audio.cue('reveal');
        s.audio.cue('voice');
      } else {
        s.audio.catchUp(s.t);
        if (s.t >= 4.7) s.audio.cue('voice');
      }
    }
    syncSoundButton(s);
  }

  var AUDIO_CUES = [
    ['awaken', 0], ['pulse', 0.15], ['form', 0.8], ['scan', 2.25],
    ['dissolve', 3.6], ['reveal', 4.7], ['voice', 4.85]
  ];

  function fireAudioCues(s, t) {
    if (!s.audio) return;
    for (var i = 0; i < AUDIO_CUES.length; i++) {
      var c = AUDIO_CUES[i];
      if (t >= c[1] && !s.flags['a_' + c[0]]) {
        s.flags['a_' + c[0]] = true;
        s.audio.cue(c[0]);
      }
    }
  }

  // -------------------------------------------------------------- lifecycle
  function play() {
    if (state || !document.body) return;
    var tier = deviceTier();
    var isStatic = tier === 'static' || prefersReducedMotion();

    var root = buildOverlay();
    var canvas = root.querySelector('canvas');
    var ctx = null;
    if (!isStatic) {
      try { ctx = canvas.getContext('2d', { alpha: false }); } catch (e) { ctx = null; }
      if (!ctx) isStatic = true;
    }

    state = {
      root: root, canvas: canvas, ctx: ctx, tier: tier, isStatic: isStatic,
      returnFocus: document.activeElement, timers: [], raf: 0, listeners: [],
      t: 0, last: 0, running: false, leaving: false, flags: {}
    };

    document.body.insertBefore(root, document.body.firstChild);
    document.documentElement.classList.add('aarvi-intro-open');
    bindInteraction();
    try { setupAudio(state); } catch (e) { state.audio = null; }

    if (isStatic) {
      root.classList.add('is-static', 'is-brand');
      canvas.hidden = true;
      if (state.audio) { state.audio.cue('reveal'); state.audio.cue('voice'); }
      later(beginExit, STATIC_HOLD_MS);
    } else {
      try {
        setupScene();
      } catch (e) {
        fail(e);
        return;
      }
      later(finish, SAFETY_MS);
      start();
    }
    var skipBtn = root.querySelector('.aarvi-intro__skip');
    try { skipBtn.focus({ preventScroll: true }); } catch (e) { skipBtn.focus(); }
  }

  function later(fn, ms) { if (state) state.timers.push(setTimeout(fn, ms)); }

  function listen(target, type, fn, opts) {
    target.addEventListener(type, fn, opts);
    state.listeners.push([target, type, fn, opts]);
  }

  function bindInteraction() {
    var root = state.root;
    var skipBtn = root.querySelector('.aarvi-intro__skip');
    var soundBtn = root.querySelector('.aarvi-intro__sound');
    listen(skipBtn, 'click', skip);
    listen(soundBtn, 'click', toggleSound);
    listen(root, 'pointerdown', function (e) {
      if (!(e.target.closest && e.target.closest('button'))) skip();
    });
    listen(document, 'keydown', function (e) {
      if (!state || state.leaving) return;
      var k = e.key;
      if (k === 'Tab' || k === 'Shift' || k === 'Control' || k === 'Alt' || k === 'Meta' ||
          k === 'CapsLock' || k === 'Insert') return;
      if ((e.target === skipBtn || e.target === soundBtn) && (k === 'Enter' || k === ' ')) {
        e.stopPropagation();  // keep page shortcuts (e.g. Space = recognise) out; native click still fires
        return;
      }
      e.preventDefault();
      e.stopPropagation();
      skip();
    }, true);
    // Focus leaving the overlay (Tab / Shift+Tab / AT navigation) ends the intro.
    listen(document, 'focusin', function (e) {
      if (state && !state.root.contains(e.target)) { state.returnFocus = null; finish(); }
    });
    listen(document, 'visibilitychange', onVisibility);
    if (window.matchMedia) {
      var mq = window.matchMedia('(prefers-reduced-motion: reduce)');
      if (mq.addEventListener) listen(mq, 'change', function (e) { if (e.matches) skip(); });
    }
    listen(window, 'resize', function () { if (state) state.needsResize = true; });
  }

  function onVisibility() {
    if (!state || state.isStatic) return;
    if (document.hidden) {
      state.running = false;
      if (state.raf) cancelAnimationFrame(state.raf);
      state.raf = 0;
    } else if (!state.leaving) {
      start();
    }
  }

  function start() {
    if (!state || state.running) return;
    state.running = true;
    state.last = 0;
    state.raf = requestAnimationFrame(frame);
  }

  function skip() {
    if (!state || state.leaving) return;
    if (state.audio) state.audio.stop(true);
    state.root.classList.add('is-skipping');
    beginExit(SKIP_MS);
  }

  function beginExit(ms) {
    if (!state || state.leaving) return;
    state.leaving = true;
    state.root.classList.add('is-leaving');
    later(finish, (typeof ms === 'number' ? ms : EXIT_MS) + 40);
  }

  // The intro is decorative: any failure removes it so the page stays usable.
  function fail(err) {
    if (window.console && console.warn) console.warn('AARVI intro skipped:', err);
    finish();
  }

  function finish() {
    if (!state) return;
    var s = state;
    state = null;
    s.running = false;
    if (s.raf) cancelAnimationFrame(s.raf);
    s.timers.forEach(clearTimeout);
    if (s.audio) s.audio.stop(false);  // natural end: let the voice and tails finish
    s.listeners.forEach(function (l) { l[0].removeEventListener(l[1], l[2], l[3]); });
    var hadFocus = s.root.contains(document.activeElement);
    if (s.canvas) { s.canvas.width = 0; s.canvas.height = 0; }
    if (s.root.parentNode) s.root.parentNode.removeChild(s.root);
    document.documentElement.classList.remove('aarvi-intro-open');
    if (hadFocus || document.activeElement === document.body) {
      var back = s.returnFocus && s.returnFocus !== document.body && document.contains(s.returnFocus)
        ? s.returnFocus : document.getElementById('main');
      if (back) { try { back.focus({ preventScroll: true }); } catch (e) { back.focus(); } }
    }
    try {
      document.dispatchEvent(new CustomEvent('aarvi:intro-end'));
    } catch (e) { /* very old browsers */ }
  }

  // --------------------------------------------------------------- scene
  function setupScene() {
    var s = state;
    var counts = { desktop: 1400, tablet: 900, mobile: 520, low: 340 };
    var n = counts[s.tier] || 900;
    if ((navigator.hardwareConcurrency || 8) <= 4) n = Math.round(n * 0.75);
    var simple = s.tier === 'mobile' || s.tier === 'low';
    var rng = mulberry32(0xA4A2);
    s.P = buildParticles(n, simple, rng);
    var lm = buildLandmarks();
    s.L = lm.pts;
    s.reticles = lm.reticles;
    s.edges = buildEdges(s.L, simple ? 2 : 3);
    s.lit = new Float32Array(s.L.length).fill(-1);
    s.lpx = new Float32Array(s.L.length);
    s.lpy = new Float32Array(s.L.length);
    s.stride = 1;
    s.perf = { frames: 0, sum: 0 };
    s.spriteCyan = makeSprite(CYAN, '226,250,255');
    s.spriteTeal = makeSprite(TEAL, '200,245,240');
    s.spriteWhite = makeSprite('210,246,252', '255,255,255');
    s.brandEl = s.root.querySelector('.aarvi-intro__mark');
    resize();
  }

  function resize() {
    var s = state;
    var W = window.innerWidth, H = window.innerHeight;
    var cap = s.tier === 'desktop' ? 2 : s.tier === 'low' ? 1 : 1.5;
    var dpr = Math.min(window.devicePixelRatio || 1, cap);
    s.W = W; s.H = H; s.dpr = dpr;
    s.canvas.width = Math.round(W * dpr);
    s.canvas.height = Math.round(H * dpr);
    s.cx = W / 2; s.cy = H / 2;
    s.s = Math.min(H * 0.3, W * 0.36);
    s.sizeScale = Math.max(0.7, Math.min(1.3, s.s / 170));

    var bw = Math.max(2, Math.round(W / 4)), bh = Math.max(2, Math.round(H / 4));
    var bg = document.createElement('canvas');
    bg.width = bw; bg.height = bh;
    var b = bg.getContext('2d');
    var g = b.createRadialGradient(bw / 2, bh * 0.46, 0, bw / 2, bh * 0.46, Math.max(bw, bh) * 0.75);
    g.addColorStop(0, '#0B1C30');
    g.addColorStop(0.45, '#091525');
    g.addColorStop(1, '#050914');
    b.fillStyle = g;
    b.fillRect(0, 0, bw, bh);
    s.bg = bg;

    var bwid = s.s * 1.05;
    var lg = s.ctx.createLinearGradient(s.cx - bwid, 0, s.cx + bwid, 0);
    lg.addColorStop(0, 'rgba(' + CYAN + ',0)');
    lg.addColorStop(0.22, 'rgba(' + CYAN + ',1)');
    lg.addColorStop(0.78, 'rgba(' + CYAN + ',1)');
    lg.addColorStop(1, 'rgba(' + CYAN + ',0)');
    s.beamGrad = lg;
    s.beamHalf = bwid;

    var r = s.brandEl.getBoundingClientRect();
    if (r.width > 0) {
      s.mx = r.left + r.width / 2; s.my = r.top + r.height / 2; s.ms = r.width / 2;
    } else {
      s.mx = s.cx; s.my = s.cy - s.s * 0.25; s.ms = s.s * 0.4;
    }
    s.needsResize = false;
  }

  function frame(now) {
    var s = state;
    if (!s || !s.running) return;
    s.raf = 0;
    try {
      // Real time down to 10 fps keeps the 6 s timeline; longer stalls are clamped.
      var dt = s.last ? Math.min((now - s.last) / 1000, 0.1) : 1 / 60;
      s.last = now;
      s.t += dt;
      if (s.needsResize) resize();
      adaptQuality(s, dt);
      render(s, s.t);
      timelineClasses(s, s.t);
      fireAudioCues(s, s.t);
      if (s.t >= EXIT_AT) beginExit();
    } catch (e) {
      fail(e);
      return;
    }
    if (state === s && s.running && s.t < EXIT_AT + 1) s.raf = requestAnimationFrame(frame);
  }

  function adaptQuality(s, dt) {
    if (s.t < 0.9 || s.perf.frames > 45) return;
    s.perf.frames++;
    s.perf.sum += dt;
    if (s.perf.frames === 45 && s.perf.sum / 45 > 1 / 40) s.stride = 2;
  }

  function setFlag(s, key, cls, on) {
    if (s.flags[key]) return;
    s.flags[key] = true;
    if (on) s.root.classList.add(cls); else s.root.classList.remove(cls);
  }

  function timelineClasses(s, t) {
    if (t >= 2.3) setFlag(s, 'h1', 'is-hud-1', true);
    if (t >= 3.15) setFlag(s, 'h2', 'is-hud-2', true);
    if (t >= 3.6) setFlag(s, 'hoff', 'is-hud-off', true);
    if (t >= 4.7) setFlag(s, 'brand', 'is-brand', true);
  }

  var PX = 0, PY = 0, PK = 1;
  function project(s, fx, fy, fz, cos, sin) {
    var x1 = fx * cos + fz * sin;
    var z1 = -fx * sin + fz * cos;
    PK = 3.2 / (3.2 - z1);
    PX = s.cx + x1 * s.s * PK;
    PY = s.cy + fy * s.s * PK;
  }

  function render(s, t) {
    var ctx = s.ctx, P = s.P, sc = s.s;
    ctx.setTransform(s.dpr, 0, 0, s.dpr, 0, 0);
    ctx.globalCompositeOperation = 'source-over';
    ctx.globalAlpha = 1;
    ctx.drawImage(s.bg, 0, 0, s.W, s.H);
    ctx.globalCompositeOperation = 'lighter';

    var yaw = 0.14 * Math.sin(t * 0.8 - 0.6);
    var cos = Math.cos(yaw), sin = Math.sin(yaw);

    // Scene 1: seed glow and awakening pulse.
    if (t < 1.1) {
      var seedA = smooth(0, 0.15, t) * (1 - 0.8 * smooth(0.55, 1.05, t));
      var seedR = 10 + 14 * easeOutCubic(clamp01(t / 0.6));
      ctx.globalAlpha = seedA * 0.8;
      ctx.drawImage(s.spriteWhite, s.cx - seedR, s.cy - seedR, seedR * 2, seedR * 2);
      var p = clamp01((t - 0.12) / 0.75);
      if (p > 0 && p < 1) {
        ctx.globalAlpha = 0.32 * (1 - p);
        ctx.strokeStyle = 'rgba(' + CYAN + ',1)';
        ctx.lineWidth = 1.2;
        ctx.beginPath();
        ctx.arc(s.cx, s.cy, easeOutCubic(p) * sc * 1.1, 0, Math.PI * 2);
        ctx.stroke();
      }
    }

    // Scan beam position (scene 3).
    var scanning = t >= 2.2 && t <= 3.65;
    var beamTop = s.cy - 1.35 * sc, beamBottom = s.cy + 1.32 * sc;
    var beamY = lerp(beamTop, beamBottom, easeInOutSine(clamp01((t - 2.25) / 1.25)));
    var beamA = smooth(2.2, 2.35, t) * (1 - smooth(3.45, 3.62, t));
    var band = Math.max(18, sc * 0.16);

    // Landmarks (projected once per frame, reused by mesh and reticles).
    var lmA = smooth(1.5, 2.1, t) * (1 - smooth(3.6, 3.95, t));
    if (lmA > 0) {
      for (var j = 0; j < s.L.length; j++) {
        var lx = s.L[j][0], ly = s.L[j][1];
        project(s, lx, ly, faceDepth(lx, ly), cos, sin);
        s.lpx[j] = PX; s.lpy[j] = PY;
        if (scanning && s.lit[j] < 0 && beamY >= PY) {
          s.lit[j] = t;
          if (s.audio) s.audio.tick();
        }
      }
      drawMesh(s, t, lmA);
    }

    // Particles.
    var sprites = [s.spriteCyan, s.spriteTeal];
    var brandFade = 1 - 0.65 * smooth(4.85, 5.4, t);
    var stride = s.stride, sizeScale = s.sizeScale;
    var mx = s.mx, my = s.my, ms = s.ms;
    for (var i = 0; i < P.n; i += stride) {
      if (t < P.st[i]) continue;
      project(s, P.fx[i], P.fy[i], P.fz[i], cos, sin);
      var fxs = PX, fys = PY, k = PK, x, y, alpha, size;
      if (t < P.ds[i]) {
        var u = easeInOutCubic(clamp01((t - P.st[i]) / P.du[i]));
        x = bez(s.cx, s.cx + P.c1x[i] * sc, fxs + P.c2x[i] * sc, fxs, u);
        y = bez(s.cy, s.cy + P.c1y[i] * sc, fys + P.c2y[i] * sc, fys, u);
        var amp = (1 - u) * 0.05 * sc + 0.003 * sc;
        x += Math.sin(t * 1.7 + P.ph[i]) * amp;
        y += Math.cos(t * 1.3 + P.ph[i] * 1.3) * amp;
        alpha = P.al[i] * smooth(0, 0.25, t - P.st[i]) * (0.75 + 0.25 * k);
        size = P.sz[i] * (0.6 + 0.4 * u) * k;
        if (i === 0 && t < 0.8) { alpha = 1; size = 1.8; }
      } else {
        var v = easeInOutCubic(clamp01((t - P.ds[i]) / 0.8));
        var ox = fxs - s.cx, oy = fys - s.cy, sw = P.sw[i];
        var d1x = fxs + ox * 0.25 - oy * 0.3 * sw, d1y = fys + oy * 0.25 + ox * 0.3 * sw;
        var tx = P.lx[i] * ms, ty = P.ly[i] * ms;
        var ra = sw * 1.2, rc = Math.cos(ra), rs = Math.sin(ra);
        var d2x = mx + (tx * rc - ty * rs) * 1.5, d2y = my + (tx * rs + ty * rc) * 1.5;
        x = bez(fxs, d1x, d2x, mx + tx, v);
        y = bez(fys, d1y, d2y, my + ty, v);
        var logoA = P.lk[i] === 2 ? 0.35 : 0.85;
        alpha = lerp(P.al[i], logoA, v);
        size = lerp(P.sz[i] * k, P.lk[i] === 2 ? 0.8 : 1.15, v);
        if (t > 4.6) {
          alpha *= (0.8 + 0.2 * Math.sin(t * 4 + P.ph[i])) * (P.lk[i] === 2 ? 1 - smooth(4.9, 5.4, t) : brandFade);
        }
      }
      if (scanning) {
        var d = Math.abs(y - beamY);
        if (d < band) {
          var b = 1 - d / band;
          alpha += b * 0.7 * beamA;
          size *= 1 + b * 0.9 * beamA;
          y -= b * b * 3 * beamA;
        } else if (y < beamY) {
          alpha *= 1 + 0.15 * beamA;
        }
      }
      if (alpha <= 0.01) continue;
      var r = size * 3 * sizeScale;
      ctx.globalAlpha = alpha > 1 ? 1 : alpha;
      ctx.drawImage(sprites[P.kind[i]], x - r, y - r, r * 2, r * 2);
    }

    if (beamA > 0) drawBeam(s, beamY, beamA);
    drawTracking(s, t);

    // Scene 5: soft confirmation pulse from the soundwave bars (centre y 351 of 512).
    var lp = clamp01((t - 4.65) / 0.65);
    if (lp > 0 && lp < 1) {
      ctx.globalAlpha = 0.22 * (1 - lp);
      ctx.strokeStyle = 'rgba(' + CYAN + ',1)';
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.arc(mx, my + ms * 0.37, ms * lerp(0.23, 1.0, easeOutCubic(lp)), 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    ctx.globalCompositeOperation = 'source-over';
  }

  function drawMesh(s, t, a) {
    var ctx = s.ctx, e = s.edges, i;
    ctx.strokeStyle = 'rgba(' + CYAN + ',1)';
    ctx.lineWidth = 0.6;
    ctx.globalAlpha = 0.2 * a;
    ctx.beginPath();
    for (i = 0; i < e.length; i += 2) {
      ctx.moveTo(s.lpx[e[i]], s.lpy[e[i]]);
      ctx.lineTo(s.lpx[e[i + 1]], s.lpy[e[i + 1]]);
    }
    ctx.stroke();
    if (s.stride === 1) {
      ctx.globalAlpha = 0.28 * a;
      ctx.beginPath();
      var any = false;
      for (i = 0; i < e.length; i += 2) {
        if (s.lit[e[i]] >= 0 && s.lit[e[i + 1]] >= 0) {
          ctx.moveTo(s.lpx[e[i]], s.lpy[e[i]]);
          ctx.lineTo(s.lpx[e[i + 1]], s.lpy[e[i + 1]]);
          any = true;
        }
      }
      if (any) ctx.stroke();
    }
    for (i = 0; i < s.L.length; i++) {
      var litAge = s.lit[i] >= 0 ? t - s.lit[i] : -1;
      var glow = litAge >= 0 ? 0.55 + 0.45 * Math.exp(-litAge * 3) : 0;
      var r = (2.2 + glow * 2.5) * s.sizeScale;
      ctx.globalAlpha = a * (0.4 + glow * 0.6);
      ctx.drawImage(s.spriteWhite, s.lpx[i] - r * 2, s.lpy[i] - r * 2, r * 4, r * 4);
      if (litAge >= 0 && litAge < 0.6) {
        var q = litAge / 0.6;
        ctx.globalAlpha = a * 0.35 * (1 - q);
        ctx.strokeStyle = 'rgba(' + CYAN + ',1)';
        ctx.lineWidth = 0.8;
        ctx.beginPath();
        ctx.arc(s.lpx[i], s.lpy[i], 3 + q * 9, 0, Math.PI * 2);
        ctx.stroke();
      }
    }
  }

  function drawBeam(s, y, a) {
    var ctx = s.ctx, x0 = s.cx - s.beamHalf, w = s.beamHalf * 2;
    ctx.fillStyle = s.beamGrad;
    if (s.stride === 1) {
      for (var k = 0; k < 6; k++) {
        ctx.globalAlpha = a * 0.055 * (1 - k / 6);
        ctx.fillRect(x0, y - (k + 1) * 10, w, 10);
      }
    }
    ctx.globalAlpha = a * 0.16;
    ctx.fillRect(x0, y - 7, w, 14);
    ctx.globalAlpha = a * 0.3;
    ctx.fillRect(x0, y - 2.5, w, 5);
    ctx.globalAlpha = a * 0.95;
    ctx.fillRect(x0, y - 0.75, w, 1.5);
  }

  function drawTracking(s, t) {
    var a = smooth(2.2, 2.5, t) * (1 - smooth(3.55, 3.8, t));
    if (a <= 0) return;
    var ctx = s.ctx, sc = s.s;
    var l = s.cx - 0.98 * sc, r = s.cx + 0.98 * sc, top = s.cy - 1.38 * sc, bot = s.cy + 1.36 * sc;
    var c = Math.max(14, sc * 0.12);
    ctx.strokeStyle = 'rgba(' + CYAN + ',1)';
    ctx.lineWidth = 1;
    ctx.globalAlpha = a * 0.5;
    ctx.beginPath();
    ctx.moveTo(l, top + c); ctx.lineTo(l, top); ctx.lineTo(l + c, top);
    ctx.moveTo(r - c, top); ctx.lineTo(r, top); ctx.lineTo(r, top + c);
    ctx.moveTo(l, bot - c); ctx.lineTo(l, bot); ctx.lineTo(l + c, bot);
    ctx.moveTo(r - c, bot); ctx.lineTo(r, bot); ctx.lineTo(r, bot - c);
    ctx.stroke();
    for (var i = 0; i < s.reticles.length; i++) {
      var j = s.reticles[i];
      if (s.lit[j] < 0) continue;
      var ra = a * smooth(0, 0.25, t - s.lit[j]);
      var x = s.lpx[j], y = s.lpy[j], rad = Math.max(7, sc * 0.06);
      ctx.globalAlpha = ra * 0.55;
      ctx.beginPath();
      ctx.arc(x, y, rad, 0, Math.PI * 2);
      ctx.moveTo(x - rad - 4, y); ctx.lineTo(x - rad + 2, y);
      ctx.moveTo(x + rad - 2, y); ctx.lineTo(x + rad + 4, y);
      ctx.moveTo(x, y - rad - 4); ctx.lineTo(x, y - rad + 2);
      ctx.moveTo(x, y + rad - 2); ctx.lineTo(x, y + rad + 4);
      ctx.stroke();
    }
  }

  // ------------------------------------------------------------ public API
  function isActive() { return !!state; }

  window.AarviIntro = { play: play, skip: skip, isActive: isActive };

  document.querySelectorAll('[data-aarvi-intro-replay]').forEach(function (btn) {
    btn.addEventListener('click', function () { play(); });
  });

  // First visit to the dashboard only. Mark as seen up front so a reload
  // mid-intro never replays it.
  var path = window.location.pathname;
  if ((path === '/' || path === '/classic' || path.endsWith('/index')) && storageGet() !== 'true') {
    storageSet();
    try { play(); } catch (e) { fail(e); }
  }
})();
