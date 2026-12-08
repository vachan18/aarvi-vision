import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { E2E_PASSCODE } from './constants';

/** Collects console errors, CSP violations and uncaught exceptions for a page. */
function watchProblems(page: Page): string[] {
  const problems: string[] = [];
  page.on('console', (msg) => {
    if (msg.type() === 'error') problems.push(`console: ${msg.text()}`);
  });
  page.on('pageerror', (err) => problems.push(`pageerror: ${err.message}`));
  return problems;
}

async function cspViolations(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __csp?: string[] }).__csp ?? []);
}

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __csp: string[] }).__csp = seen;
    document.addEventListener('securitypolicyviolation', (e) => {
      seen.push(`${e.violatedDirective} ${e.blockedURI}`);
    });
  });
});

test('serves the app under the production CSP with no violations or console errors', async ({ page }) => {
  const problems = watchProblems(page);
  const response = await page.goto('/app/');
  expect(response?.status()).toBe(200);
  const csp = response?.headers()['content-security-policy'] ?? '';
  expect(csp).toContain("script-src 'self' 'nonce-");
  expect(csp).not.toContain('unsafe-inline');

  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
  // Live data from the real API.
  await expect(page.getByText(/AARVI is running, version/)).toBeVisible();

  // The sign-in dialog uses Radix's scroll lock, which injects a <style> tag: it must carry the nonce.
  await page.getByRole('button', { name: 'Admin sign-in' }).click();
  await expect(page.getByRole('dialog', { name: 'Admin sign-in' })).toBeVisible();
  await page.keyboard.press('Escape');

  expect(await cspViolations(page)).toEqual([]);
  expect(problems).toEqual([]);
});

test('deep links load directly and unknown pages show a 404 page', async ({ page }) => {
  await page.goto('/app/history');
  await expect(page.getByRole('heading', { level: 1, name: 'Recognition history' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Open Recognition history/ })).toHaveAttribute(
    'href',
    '/history',
  );

  await page.goto('/app/no-such-page');
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
});

test('admin sign-in and sign-out work against the real API', async ({ page }) => {
  await page.goto('/app/');
  await page.getByRole('button', { name: 'Admin sign-in' }).click();
  const dialog = page.getByRole('dialog', { name: 'Admin sign-in' });
  const input = dialog.getByLabel('Admin passcode');
  await expect(input).toBeFocused();

  await input.fill('not-the-passcode');
  await input.press('Enter');
  await expect(dialog.getByText('That passcode is not correct.')).toBeVisible();

  await input.fill(E2E_PASSCODE);
  await input.press('Enter');
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('button', { name: 'Sign out' })).toBeVisible();
  const status = await page.evaluate(async () => (await fetch('/api/auth/status')).json());
  expect(status).toMatchObject({ is_admin: true });

  await page.getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: 'Admin sign-in' })).toBeVisible();
  const after = await page.evaluate(async () => (await fetch('/api/auth/status')).json());
  expect(after).toMatchObject({ is_admin: false });
});

test('keyboard: the skip link is first and moves focus to the main content', async ({ page }) => {
  await page.goto('/app/');
  await expect(page.getByRole('heading', { level: 1, name: 'Dashboard' })).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#main')).toBeFocused();
});

test('mobile drawer traps focus and returns it to the menu button', async ({ page }) => {
  for (const motion of ['no-preference', 'reduce'] as const) {
    await page.emulateMedia({ reducedMotion: motion });
    await page.setViewportSize({ width: 375, height: 760 });
    await page.goto('/app/');
    const menu = page.getByRole('button', { name: 'Open navigation menu' });
    await menu.click();
    const drawer = page.getByRole('dialog', { name: 'Navigation' });
    await expect(drawer).toBeVisible();
    for (let i = 0; i < 20; i++) {
      await page.keyboard.press('Tab');
      expect(
        await drawer.evaluate((el) => el.contains(document.activeElement)),
        `${motion}: focus left the drawer`,
      ).toBe(true);
    }
    await page.keyboard.press('Escape');
    await expect(drawer).toBeHidden();
    await expect(menu).toBeFocused();
  }
});

test('the theme choice is shared with the classic pages', async ({ page }) => {
  // Day is the React default (#190); choosing Night is saved with the classic key.
  await page.goto('/app/');
  await page.getByRole('button', { name: 'Switch to Night theme' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  await page.goto('/app/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.getByRole('button', { name: 'Switch to Day theme' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
});

for (const width of [375, 768, 1280]) {
  for (const theme of ['dark', 'light'] as const) {
    test(`no axe violations and no horizontal scroll at ${width}px, ${theme} theme`, async ({ page }) => {
      await page.addInitScript((t) => {
        localStorage.setItem('theme-preference', t);
      }, theme);
      await page.setViewportSize({ width, height: 900 });
      for (const path of ['/app/', '/app/live']) {
        await page.goto(path);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await expect(page.locator('html')).toHaveAttribute('data-theme', theme);
        // Audit the settled page: text mid-fade has lower contrast than the finished design.
        await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)));
        const results = await new AxeBuilder({ page })
          .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
          .analyze();
        expect(
          results.violations.map((v) => `${v.id}: ${v.nodes.length} node(s)`),
          path,
        ).toEqual([]);
        const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
        expect(overflow, `${path} scrolls sideways`).toBeLessThanOrEqual(0);
      }
    });
  }
}

test('every Care button is at least 48px tall (Signature foundations, #190)', async ({ page }) => {
  for (const path of ['/app/', '/app/manage', '/app/register']) {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
    const short = await page.locator('button:visible').evaluateAll((buttons) =>
      buttons
        .map((b) => ({
          name: b.getAttribute('aria-label') ?? b.textContent?.trim(),
          h: b.getBoundingClientRect().height,
        }))
        .filter((b) => b.h < 47.5),
    );
    expect(short, `${path}: ${JSON.stringify(short)}`).toEqual([]);
  }
});
