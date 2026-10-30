/**
 * audio_feedback.js - Auditory chimes and sound feedback on recognition ([C15] Issue #40).
 * Synthesizes procedural Web Audio chimes locally without any external audio files.
 * Adheres strictly to CSP: zero inline handlers, accessible controls, local persistence.
 */
(function () {
  'use strict';

  var STORAGE_ENABLED_KEY = 'ai_person_chimes_enabled';
  var STORAGE_VOL_KEY = 'ai_person_chimes_volume';
  var COOLDOWN_MS = 6000;

  var audioCtx = null;
  var enabled = true;
  var volume = 0.7;
  var lastPlayedTimes = {};
  var lastUnknownTime = 0;

  // Restore preferences from localStorage
  try {
    var storedEnabled = localStorage.getItem(STORAGE_ENABLED_KEY);
    if (storedEnabled !== null) {
      enabled = storedEnabled === 'true';
    }
    var storedVol = localStorage.getItem(STORAGE_VOL_KEY);
    if (storedVol !== null) {
      volume = Math.max(0, Math.min(1, parseFloat(storedVol) || 0.7));
    }
  } catch (e) {}

  function getAudioContext() {
    if (!audioCtx) {
      var AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (AudioContextClass) {
        audioCtx = new AudioContextClass();
      }
    }
    if (audioCtx && audioCtx.state === 'suspended') {
      audioCtx.resume();
    }
    return audioCtx;
  }

  /**
   * Calculate 3D normalized stereo pan from bounding box horizontal coordinates (Section 5.1).
   * P = ((x + w/2)/W - 0.5) * 1.6, clamped to [-0.8, +0.8].
   * @param {number} boxX
   * @param {number} boxWidth
   * @param {number} frameWidth
   * @returns {number} Pan value in range [-0.8, +0.8]
   */
  function calculatePan(boxX, boxWidth, frameWidth) {
    if (!frameWidth || frameWidth <= 0) return 0;
    var centerX = (typeof boxX === 'number' ? boxX : 0) + (typeof boxWidth === 'number' ? boxWidth : 0) / 2;
    var normalized = (centerX / frameWidth) - 0.5;
    var rawPan = normalized * 1.6;
    return Math.max(-0.8, Math.min(0.8, rawPan));
  }

  /**
   * Play an ascending dual-tone chime for recognized identity with spatial panning.
   * @param {number|string} personId
   * @param {number} [panValue=0]
   */
  function playMatchChime(personId, panValue) {
    if (!enabled || volume <= 0) return;

    var now = Date.now();
    var key = String(personId || 'default');
    if (lastPlayedTimes[key] && now - lastPlayedTimes[key] < COOLDOWN_MS) {
      return; // Deduplicated
    }
    lastPlayedTimes[key] = now;

    var ctx = getAudioContext();
    if (!ctx) return;

    var t = ctx.currentTime;
    var masterGain = ctx.createGain();
    masterGain.gain.setValueAtTime(volume * 0.35, t);

    // Spatial Audio Directionality (Web Audio API StereoPannerNode)
    var pan = (typeof panValue === 'number' && !isNaN(panValue)) ? Math.max(-0.8, Math.min(0.8, panValue)) : 0;
    var pannerNode = null;
    if (ctx.createStereoPanner) {
      try {
        pannerNode = ctx.createStereoPanner();
        pannerNode.pan.setValueAtTime(pan, t);
      } catch (err) {
        pannerNode = null;
      }
    }

    if (pannerNode) {
      masterGain.connect(pannerNode);
      pannerNode.connect(ctx.destination);
    } else {
      masterGain.connect(ctx.destination);
    }

    // Tone 1: C5 (523.25 Hz)
    var osc1 = ctx.createOscillator();
    var gain1 = ctx.createGain();
    osc1.type = 'sine';
    osc1.frequency.setValueAtTime(523.25, t);
    gain1.gain.setValueAtTime(0, t);
    gain1.gain.linearRampToValueAtTime(0.8, t + 0.03);
    gain1.gain.exponentialRampToValueAtTime(0.001, t + 0.35);
    osc1.connect(gain1);
    gain1.connect(masterGain);
    osc1.start(t);
    osc1.stop(t + 0.36);

    // Tone 2: G5 (783.99 Hz)
    var osc2 = ctx.createOscillator();
    var gain2 = ctx.createGain();
    osc2.type = 'sine';
    osc2.frequency.setValueAtTime(783.99, t + 0.09);
    gain2.gain.setValueAtTime(0, t + 0.09);
    gain2.gain.linearRampToValueAtTime(1.0, t + 0.12);
    gain2.gain.exponentialRampToValueAtTime(0.001, t + 0.55);
    osc2.connect(gain2);
    gain2.connect(masterGain);
    osc2.start(t + 0.09);
    osc2.stop(t + 0.56);
  }

  /**
   * Play a subtle low single tone for unrecognized visitor with spatial panning.
   * @param {number} [panValue=0]
   */
  function playUnknownChime(panValue) {
    if (!enabled || volume <= 0) return;

    var now = Date.now();
    if (now - lastUnknownTime < COOLDOWN_MS) {
      return;
    }
    lastUnknownTime = now;

    var ctx = getAudioContext();
    if (!ctx) return;

    var t = ctx.currentTime;
    var masterGain = ctx.createGain();
    masterGain.gain.setValueAtTime(volume * 0.22, t);

    // Spatial Audio Directionality (Web Audio API StereoPannerNode)
    var pan = (typeof panValue === 'number' && !isNaN(panValue)) ? Math.max(-0.8, Math.min(0.8, panValue)) : 0;
    var pannerNode = null;
    if (ctx.createStereoPanner) {
      try {
        pannerNode = ctx.createStereoPanner();
        pannerNode.pan.setValueAtTime(pan, t);
      } catch (err) {
        pannerNode = null;
      }
    }

    if (pannerNode) {
      masterGain.connect(pannerNode);
      pannerNode.connect(ctx.destination);
    } else {
      masterGain.connect(ctx.destination);
    }

    // Subtle soft bell tone: Eb4 (311.13 Hz)
    var osc = ctx.createOscillator();
    var gain = ctx.createGain();
    osc.type = 'sine';
    osc.frequency.setValueAtTime(311.13, t);
    gain.gain.setValueAtTime(0, t);
    gain.gain.linearRampToValueAtTime(0.6, t + 0.04);
    gain.gain.exponentialRampToValueAtTime(0.001, t + 0.38);
    osc.connect(gain);
    gain.connect(masterGain);
    osc.start(t);
    osc.stop(t + 0.4);
  }

  // Bind UI controls on dashboard
  document.addEventListener('DOMContentLoaded', function () {
    var toggle = document.getElementById('toggle-chimes-enabled');
    var slider = document.getElementById('chime-volume-slider');

    if (toggle) {
      toggle.checked = enabled;
      toggle.addEventListener('change', function () {
        enabled = toggle.checked;
        try {
          localStorage.setItem(STORAGE_ENABLED_KEY, String(enabled));
        } catch (e) {}
      });
    }

    if (slider) {
      slider.value = volume;
      slider.addEventListener('input', function () {
        volume = parseFloat(slider.value);
        try {
          localStorage.setItem(STORAGE_VOL_KEY, String(volume));
        } catch (e) {}
      });
    }

    // Resume AudioContext on first user interaction anywhere
    function initUserGesture() {
      getAudioContext();
      window.removeEventListener('click', initUserGesture);
      window.removeEventListener('keydown', initUserGesture);
    }
    window.addEventListener('click', initUserGesture);
    window.addEventListener('keydown', initUserGesture);
  });

  window.AIAudioFeedback = {
    calculatePan: calculatePan,
    playMatch: playMatchChime,
    playUnknown: playUnknownChime,
    setEnabled: function (val) {
      enabled = Boolean(val);
      try {
        localStorage.setItem(STORAGE_ENABLED_KEY, String(enabled));
      } catch (e) {}
    },
    setVolume: function (val) {
      volume = Math.max(0, Math.min(1, parseFloat(val) || 0));
      try {
        localStorage.setItem(STORAGE_VOL_KEY, String(volume));
      } catch (e) {}
    },
    isEnabled: function () {
      return enabled;
    }
  };
})();

