/**
 * settings.js - Voice & Accessibility page.
 *
 * Stores choices in localStorage under the app's existing ai_person_* keys,
 * which the rest of AARVI already reads:
 *   ai_person_audio_mode, ai_person_speech_rate, ai_person_speech_cooldown
 *     -> recognition.js (Live Vision)
 *   ai_person_chimes_enabled / ai_person_chimes_volume
 *     -> audio_feedback.js (it binds the chime switch and slider itself)
 *   ai_person_text_size / ai_person_contrast / ai_person_motion, theme
 *     -> theme.js, applied on every page before first paint
 */
(function () {
  'use strict';

  var status = document.getElementById('settings-status');

  function announce(msg) {
    if (!status) return;
    status.textContent = '';
    window.setTimeout(function () { status.textContent = msg; }, 30);
  }

  function read(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function write(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* storage blocked */ }
  }

  function selectRadio(group, value) {
    var input = value && group.querySelector('input[value="' + value.replace(/"/g, '') + '"]');
    if (input) input.checked = true;
  }

  function labelFor(input) {
    var span = input.nextElementSibling;
    return span ? span.textContent.trim() : input.value;
  }

  // Plain settings consumed by Live Vision.
  Array.prototype.forEach.call(document.querySelectorAll('[data-setting]'), function (group) {
    var key = group.getAttribute('data-setting');
    selectRadio(group, read(key));
    group.addEventListener('change', function (e) {
      if (!e.target || e.target.type !== 'radio') return;
      write(key, e.target.value);
      announce(labelFor(e.target) + ' selected.');
    });
  });

  // Appearance preferences applied immediately through theme.js.
  var prefs = window.__a11yPrefs;
  Array.prototype.forEach.call(document.querySelectorAll('[data-pref]'), function (group) {
    var key = group.getAttribute('data-pref');
    selectRadio(group, prefs ? prefs.get(key) : read(key));
    group.addEventListener('change', function (e) {
      if (!e.target || e.target.type !== 'radio') return;
      if (prefs) prefs.set(key, e.target.value); else write(key, e.target.value);
      announce('Text size: ' + labelFor(e.target) + '.');
    });
  });

  Array.prototype.forEach.call(document.querySelectorAll('[data-pref-switch]'), function (input) {
    var key = input.getAttribute('data-pref-switch');
    var on = input.getAttribute('data-on');
    var off = input.getAttribute('data-off');
    input.checked = (prefs ? prefs.get(key) : read(key)) === on;
    input.addEventListener('change', function () {
      var value = input.checked ? on : off;
      if (prefs) prefs.set(key, value); else write(key, value);
      var label = document.getElementById(input.getAttribute('aria-labelledby'));
      announce((label ? label.textContent : 'Setting') + (input.checked ? ' on.' : ' off.'));
    });
  });

  var themeGroup = document.querySelector('[data-theme-setting]');
  if (themeGroup && window.__theme) {
    selectRadio(themeGroup, window.__theme.getPreference());
    themeGroup.addEventListener('change', function (e) {
      if (!e.target || e.target.type !== 'radio') return;
      window.__theme.setPreference(e.target.value);
      announce('Theme: ' + labelFor(e.target) + '.');
    });
    // Keep the radios in sync if the topbar toggle is used on this page.
    window.addEventListener('themechange', function () {
      selectRadio(themeGroup, window.__theme.getPreference());
    });
  }

  // Voice preview, honouring the selected mode and speed.
  var previewBtn = document.getElementById('voice-preview-btn');
  if (previewBtn) {
    var canSpeak = 'speechSynthesis' in window && typeof window.SpeechSynthesisUtterance !== 'undefined';
    if (!canSpeak) {
      previewBtn.disabled = true;
      document.getElementById('voice-preview-hint').textContent = 'This browser does not support spoken voice. Screen reader mode still works.';
    }
    previewBtn.addEventListener('click', function () {
      var sample = 'Mira is nearby. Recognized with a high match score.';
      if (read('ai_person_audio_mode') === 'aria') {
        announce(sample);
        return;
      }
      if (!canSpeak) return;
      var rate = parseFloat(read('ai_person_speech_rate') || '1.0');
      try {
        window.speechSynthesis.cancel();
        var u = new SpeechSynthesisUtterance(sample);
        u.lang = 'en-US';
        u.rate = isNaN(rate) ? 1 : Math.max(0.5, Math.min(2, rate));
        window.speechSynthesis.speak(u);
      } catch (e) { announce('Voice preview is not available.'); }
    });
  }

  // Chime volume readout and test tone (audio_feedback.js owns the setting).
  var slider = document.getElementById('chime-volume-slider');
  var output = document.getElementById('chime-volume-output');
  function syncOutput() { if (slider && output) output.textContent = Math.round(parseFloat(slider.value) * 100) + '%'; }
  if (slider) {
    var savedVol = read('ai_person_chimes_volume');
    if (savedVol !== null && !isNaN(parseFloat(savedVol))) slider.value = savedVol;
    slider.addEventListener('input', syncOutput);
    syncOutput();
  }
  var chimesToggle = document.getElementById('toggle-chimes-enabled');
  if (chimesToggle && read('ai_person_chimes_enabled') === 'false') chimesToggle.checked = false;
  if (chimesToggle) {
    chimesToggle.addEventListener('change', function () {
      announce('Recognition chimes ' + (chimesToggle.checked ? 'on.' : 'off.'));
    });
  }
  var chimeBtn = document.getElementById('chime-preview-btn');
  if (chimeBtn) {
    chimeBtn.addEventListener('click', function () {
      var fx = window.AIAudioFeedback;
      if (!fx || !fx.isEnabled()) { announce('Chimes are off. Turn them on to hear a test tone.'); return; }
      fx.playMatch('settings-preview-' + Date.now(), 0);
    });
  }
})();
