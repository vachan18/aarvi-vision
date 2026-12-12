import '@testing-library/jest-dom/vitest';
import { cleanup, configure } from '@testing-library/react';
import { toHaveNoViolations } from 'jest-axe';
import { afterEach, expect, vi } from 'vitest';

expect.extend(toHaveNoViolations);

// Pages are lazy routes: the first test in a file waits for Vite to transform and import the
// page, which can pass the 1 s default on a cold or busy machine. Assertions are unchanged.
configure({ asyncUtilTimeout: 5000 });

declare module 'vitest' {
  interface Assertion {
    toHaveNoViolations(): void;
  }
}

// jsdom has no matchMedia; default to a desktop, dark, motion-allowed environment.
export function mockMatchMedia(matches: (query: string) => boolean = (q) => q.includes('min-width: 1024px')) {
  Object.defineProperty(window, 'matchMedia', {
    configurable: true,
    writable: true,
    value: vi.fn((query: string) => ({
      matches: matches(query),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
}
mockMatchMedia();

afterEach(() => {
  cleanup();
  window.localStorage.clear();
  document.documentElement.removeAttribute('data-theme');
  document.documentElement.removeAttribute('data-text-size');
  document.documentElement.removeAttribute('data-contrast');
  document.documentElement.removeAttribute('data-motion');
  document.documentElement.removeAttribute('data-sidebar');
  document.documentElement.removeAttribute('data-intensity');
  mockMatchMedia();
});

// jsdom does not implement scrolling.
Element.prototype.scrollIntoView = vi.fn();
