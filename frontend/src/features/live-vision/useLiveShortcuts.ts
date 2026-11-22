import { useEffect, useRef } from 'react';

import { readStorage } from '@/lib/preferences';

/**
 * Live Vision keyboard shortcuts, the same keys as the classic page:
 * Space scans, C starts or stops the camera, M mutes, R repeats.
 * Off when "ai_person_shortcuts_enabled" is "false". Ignored while typing,
 * while a control has focus (so Space still presses buttons) and with modifiers.
 */

export interface LiveShortcutHandlers {
  scan: () => void;
  toggleCamera: () => void;
  toggleMute: () => void;
  repeat: () => void;
}

const INTERACTIVE =
  'input, textarea, select, button, a[href], summary, [role="switch"], [contenteditable="true"]';

export function shortcutsEnabled(): boolean {
  return readStorage('ai_person_shortcuts_enabled') !== 'false';
}

export function useLiveShortcuts(handlers: LiveShortcutHandlers): void {
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (!shortcutsEnabled() || event.defaultPrevented) return;
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const target = event.target as Element | null;
      if (target?.closest(INTERACTIVE) || document.querySelector('[role="dialog"]')) return;
      const key = event.key.toLowerCase();
      const action =
        event.code === 'Space' || key === ' '
          ? latest.current.scan
          : key === 'c'
            ? latest.current.toggleCamera
            : key === 'm'
              ? latest.current.toggleMute
              : key === 'r'
                ? latest.current.repeat
                : null;
      if (!action) return;
      event.preventDefault();
      action();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, []);
}
