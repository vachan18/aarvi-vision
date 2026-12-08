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

/** Sign-in, sign-out, the API key and the theme switch live in the carer menu. */
async function openCarerMenu(page: Page) {
  await page.getByRole('button', { name: /^Carer/ }).click();
  return page.getByRole('region', { name: 'Carer' });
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

  await expect(page.getByRole('heading', { level: 1, name: /^Home:/ })).toBeVisible();
  // Live data from the real API.
  await expect(page.getByText('All systems ready')).toBeVisible();

  // The sign-in dialog uses Radix's scroll lock, which injects a <style> tag: it must carry the nonce.
  await (await openCarerMenu(page)).getByRole('button', { name: 'Admin sign-in' }).click();
  await expect(page.getByRole('dialog', { name: 'Admin sign-in' })).toBeVisible();
  await page.keyboard.press('Escape');

  expect(await cspViolations(page)).toEqual([]);
  expect(problems).toEqual([]);
});

test('deep links load directly and unknown pages show a 404 page', async ({ page }) => {
  for (const [path, heading] of [
    ['/app/history', 'History'],
    ['/app/analytics', 'This week'],
    ['/app/accessibility', 'Comfort'],
    ['/app/privacy', 'Privacy & data'],
    ['/app/diagnostics', 'AARVI is healthy'],
    ['/app/live', "Who's here"],
  ] as const) {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1, name: heading })).toBeAttached();
  }

  await page.goto('/app/no-such-page');
  await expect(page.getByRole('heading', { level: 1, name: 'Page not found' })).toBeVisible();
});

test('admin sign-in and sign-out work against the real API', async ({ page }) => {
  await page.goto('/app/');
  await (await openCarerMenu(page)).getByRole('button', { name: 'Admin sign-in' }).click();
  const dialog = page.getByRole('dialog', { name: 'Admin sign-in' });
  const input = dialog.getByLabel('Admin passcode');
  await expect(input).toBeFocused();

  await input.fill('not-the-passcode');
  await input.press('Enter');
  await expect(dialog.getByText('That passcode is not correct.')).toBeVisible();

  await input.fill(E2E_PASSCODE);
  await input.press('Enter');
  await expect(dialog).toBeHidden();
  await expect(page.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Signed in/);
  const status = await page.evaluate(async () => (await fetch('/api/auth/status')).json());
  expect(status).toMatchObject({ is_admin: true });

  await (await openCarerMenu(page)).getByRole('button', { name: 'Sign out' }).click();
  await expect(page.getByRole('button', { name: /^Carer/ })).toHaveAccessibleName(/Not signed in/);
  const after = await page.evaluate(async () => (await fetch('/api/auth/status')).json());
  expect(after).toMatchObject({ is_admin: false });
});

test('keyboard: the skip link is first and moves focus to the main content', async ({ page }) => {
  await page.goto('/app/');
  await expect(page.getByRole('heading', { level: 1, name: /^Home:/ })).toBeVisible();
  await page.keyboard.press('Tab');
  await expect(page.getByRole('link', { name: 'Skip to main content' })).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.locator('#main')).toBeFocused();
});

test('phones get the tabs at the bottom with Who’s here in the middle; search opens with Ctrl K', async ({
  page,
}) => {
  await page.setViewportSize({ width: 375, height: 760 });
  await page.goto('/app/');
  await expect(page.getByRole('navigation', { name: 'Main' })).toBeHidden();
  const tabs = page.getByRole('navigation', { name: 'Tabs' });
  await expect(tabs).toBeVisible();
  await tabs.getByRole('link', { name: 'Activity' }).click();
  await expect(page.getByRole('heading', { level: 1, name: 'History' })).toBeVisible();
  await expect(tabs.getByRole('link', { name: 'Activity' })).toHaveAttribute('aria-current', 'page');

  await page.setViewportSize({ width: 1280, height: 900 });
  await page.keyboard.press('Control+k');
  const search = page.getByRole('dialog', { name: 'Search' });
  await search.getByRole('combobox').fill('privacy');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { level: 1, name: 'Privacy & data' })).toBeVisible();
});

test('the theme choice is shared with the classic pages', async ({ page }) => {
  // Day is the React default (#190); choosing Night is saved with the classic key.
  await page.goto('/app/');
  await (await openCarerMenu(page)).getByRole('button', { name: 'Switch to Night theme' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  await page.goto('/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');

  await page.goto('/app/');
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await (await openCarerMenu(page)).getByRole('button', { name: 'Switch to Day theme' }).click();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'light');
});

for (const width of [375, 768, 1280]) {
  for (const theme of ['dark', 'light'] as const) {
    test(`no axe violations and no horizontal scroll at ${width}px, ${theme} theme`, async ({ page }) => {
      await page.addInitScript((t) => {
        localStorage.setItem('theme-preference', t);
      }, theme);
      await page.setViewportSize({ width, height: 900 });
      for (const path of [
        '/app/',
        '/app/live',
        '/app/history',
        '/app/analytics',
        '/app/accessibility',
        '/app/privacy',
        '/app/diagnostics',
      ]) {
        await page.goto(path);
        await expect(page.getByRole('heading', { level: 1 })).toBeAttached();
        // Let each page's data arrive, so the audit sees the finished page rather than "Loading…".
        await page.waitForLoadState('networkidle');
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
        const overflow = await page.evaluate(() => {
          const width = document.documentElement.scrollWidth - window.innerWidth;
          // Name the widest culprits, so a failure says what to fix.
          const culprits = [...document.querySelectorAll('body *')]
            .filter((el) => el.getBoundingClientRect().right > window.innerWidth + 1)
            .slice(-3)
            .map((el) => `${el.tagName.toLowerCase()} "${(el.textContent ?? '').trim().slice(0, 40)}"`);
          return { width, culprits };
        });
        expect(
          overflow.width,
          `${path} scrolls sideways: ${overflow.culprits.join(', ')}`,
        ).toBeLessThanOrEqual(0);
      }
    });
  }
}

test('every button is at least 48px tall (Signature foundations, #190)', async ({ page }) => {
  for (const path of [
    '/app/',
    '/app/manage',
    '/app/register',
    '/app/history',
    '/app/analytics',
    '/app/accessibility',
    '/app/privacy',
    '/app/diagnostics',
    '/app/live',
  ]) {
    await page.goto(path);
    await expect(page.getByRole('heading', { level: 1 })).toBeAttached();
    await page.waitForLoadState('networkidle');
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
