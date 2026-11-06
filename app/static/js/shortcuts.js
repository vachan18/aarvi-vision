/**
 * shortcuts.js - Global accessible keyboard shortcuts manager ([C5] Issue #30).
 * Keybindings:
 *   Space = Trigger Recognition
 *   C = Toggle Camera On / Off
 *   M = Toggle Mute Speech
 *   R = Repeat Last Announcement
 *   ? = Open Keybindings Cheat Sheet
 *   Esc = Close Any Open Dialog
 * Strictly adheres to CSP: no inline handlers, full screen-reader announcements.
 */
(function () {
  'use strict';

  const STORAGE_KEY = 'ai_person_shortcuts_enabled';
  const shortcutsModal = document.getElementById('shortcuts-modal');
  const closeShortcutsBtn = document.getElementById('close-shortcuts-btn');
  const openShortcutsBtn = document.getElementById('open-shortcuts-btn');
  const toggleShortcutsEnabled = document.getElementById('toggle-shortcuts-enabled');
  const announcer = document.getElementById('shortcuts-announcer');

  let isEnabled = localStorage.getItem(STORAGE_KEY) !== 'false';

  let modalTriggerEl = null;

  function announce(message) {
    if (announcer) {
      announcer.textContent = '';
      setTimeout(function () {
        announcer.textContent = message;
      }, 50);
    }
  }

  function openModal() {
    if (!shortcutsModal) return;
    modalTriggerEl = document.activeElement;
    shortcutsModal.hidden = false;
    shortcutsModal.classList.remove('modal-overlay--closing');
    if (closeShortcutsBtn) closeShortcutsBtn.focus();
    announce('Keyboard shortcuts cheat sheet opened.');
  }

  function closeModal() {
    if (!shortcutsModal || shortcutsModal.hidden) return;
    shortcutsModal.classList.add('modal-overlay--closing');
    setTimeout(function () {
      shortcutsModal.hidden = true;
      shortcutsModal.classList.remove('modal-overlay--closing');
      if (modalTriggerEl && typeof modalTriggerEl.focus === 'function') {
        modalTriggerEl.focus();
        modalTriggerEl = null;
      } else if (openShortcutsBtn) {
        openShortcutsBtn.focus();
      }
    }, 200);
  }

  // Toggle configuration
  if (toggleShortcutsEnabled) {
    toggleShortcutsEnabled.checked = isEnabled;
    toggleShortcutsEnabled.addEventListener('change', function () {
      isEnabled = toggleShortcutsEnabled.checked;
      localStorage.setItem(STORAGE_KEY, isEnabled ? 'true' : 'false');
      announce(isEnabled ? 'Keyboard shortcuts enabled.' : 'Keyboard shortcuts disabled.');
    });
  }

  if (openShortcutsBtn) {
    openShortcutsBtn.addEventListener('click', openModal);
  }

  const drawerShortcutsBtn = document.getElementById('drawer-shortcuts-btn');
  if (drawerShortcutsBtn) {
    drawerShortcutsBtn.addEventListener('click', function () {
      if (typeof window.closeMobileNavDrawer === 'function') {
        window.closeMobileNavDrawer(false);
      }
      openModal();
    });
  }

  if (closeShortcutsBtn) {
    closeShortcutsBtn.addEventListener('click', closeModal);
  }

  // Global Keydown Handler
  document.addEventListener('keydown', function (e) {
    // If typing in input, textarea, select, or editable element, bypass shortcuts except Escape
    const tag = (e.target && e.target.tagName) ? e.target.tagName.toLowerCase() : '';
    const isInput = tag === 'input' || tag === 'textarea' || tag === 'select' || (e.target && e.target.isContentEditable);

    if (shortcutsModal && !shortcutsModal.hidden) {
      if (e.key === 'Escape') {
        closeModal();
        return;
      }
      if (e.key === 'Tab') {
        const focusables = shortcutsModal.querySelectorAll(
          'button:not([disabled]), [href], input:not([disabled]), [tabindex]:not([tabindex="-1"])'
        );
        if (focusables.length > 0) {
          const first = focusables[0];
          const last = focusables[focusables.length - 1];
          if (e.shiftKey) {
            if (document.activeElement === first) {
              last.focus();
              e.preventDefault();
            }
          } else {
            if (document.activeElement === last) {
              first.focus();
              e.preventDefault();
            }
          }
        }
        return;
      }
    }

    if (isInput) return;

    // Open Cheat Sheet with '?' or Shift + '/'
    if (e.key === '?' || (e.shiftKey && e.key === '/')) {
      e.preventDefault();
      if (shortcutsModal && !shortcutsModal.hidden) {
        closeModal();
      } else {
        openModal();
      }
      return;
    }

    if (!isEnabled) return;

    // Action Keybindings
    if (e.key === ' ' || e.code === 'Space') {
      const recBtn = document.getElementById('recognize-btn');
      if (recBtn && !recBtn.disabled) {
        e.preventDefault();
        recBtn.click();
        announce('Face recognition triggered.');
      }
    } else if (e.key === 'c' || e.key === 'C') {
      const startBtn = document.getElementById('start-camera');
      const stopBtn = document.getElementById('stop-camera');
      if (stopBtn && !stopBtn.disabled && !stopBtn.hidden) {
        e.preventDefault();
        stopBtn.click();
        announce('Camera stopped via shortcut.');
      } else if (startBtn && !startBtn.disabled && !startBtn.hidden) {
        e.preventDefault();
        startBtn.click();
        announce('Camera started via shortcut.');
      }
    } else if (e.key === 'm' || e.key === 'M') {
      const muteBtn = document.getElementById('mute-speech-btn');
      if (muteBtn && !muteBtn.disabled) {
        e.preventDefault();
        muteBtn.click();
        const isMuted = muteBtn.getAttribute('aria-pressed') === 'true';
        announce(isMuted ? 'Voice feedback muted via shortcut.' : 'Voice feedback unmuted via shortcut.');
      }
    } else if (e.key === 'r' || e.key === 'R') {
      const repeatBtn = document.getElementById('repeat-speech-btn');
      if (repeatBtn && !repeatBtn.disabled) {
        e.preventDefault();
        repeatBtn.click();
        announce('Repeating announcement via shortcut.');
      }
    }
  });
})();

