import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type APIRequestContext, type BrowserContext, type Page } from '@playwright/test';

import { E2E_PASSCODE } from './constants';

/**
 * People ([O3] #142) against the real Flask app: registration wizard, directory,
 * person profile and the live cross-tab refresh. Names are unique per run because
 * the e2e server's data directory is shared by every spec.
 */

const FACE_PATH = join(import.meta.dirname, '..', '..', 'tests', 'data', 'sample_face.jpg');
const FACE = readFileSync(FACE_PATH);
const AXE_TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'];

const uniqueName = (prefix: string) => `${prefix} ${Date.now().toString(36)}`;

// Record CSP violations: photo previews must display under img-src 'self' data:.
async function recordCsp(context: BrowserContext) {
  await context.addInitScript(() => {
    const seen: string[] = [];
    (window as unknown as { __csp: string[] }).__csp = seen;
    document.addEventListener('securitypolicyviolation', (e) => {
      seen.push(`${e.violatedDirective} ${e.blockedURI}`);
    });
  });
}

test.beforeEach(async ({ context }) => {
  await recordCsp(context);
});

async function cspViolations(page: Page): Promise<string[]> {
  return page.evaluate(() => (window as unknown as { __csp?: string[] }).__csp ?? []);
}

type StorageState = Awaited<ReturnType<BrowserContext['storageState']>>;

/**
 * Tests that need an admin session start signed in. The login API allows 10 attempts a
 * minute per client, so one login per worker keeps the whole e2e run under that limit.
 */
const adminTest = test.extend<object, { adminState: StorageState }>({
  adminState: [
    async ({ browser }, use, workerInfo) => {
      const context = await browser.newContext({ baseURL: workerInfo.project.use.baseURL });
      const login = await context.request.post('/api/auth/login', { data: { passcode: E2E_PASSCODE } });
      expect(login.ok()).toBe(true);
      const state = await context.storageState();
      await context.close();
      await use(state);
    },
    { scope: 'worker' },
  ],
  storageState: async ({ adminState }, use) => {
    await use(adminState);
  },
});

/** Register a person through the API (the context must be signed in), with `photos` copies of the sample face. */
async function createPerson(request: APIRequestContext, name: string, photos = 1): Promise<number> {
  const created = await request.post('/api/persons', {
    multipart: { name, consent: 'true', images: { name: 'front.jpg', mimeType: 'image/jpeg', buffer: FACE } },
  });
  expect(created.status(), await created.text()).toBe(201);
  const { person } = (await created.json()) as { person: { id: number } };
  // Playwright's multipart takes one value per key, so extra photos are added one by one.
  for (let i = 1; i < photos; i++) {
    const added = await request.post(`/api/persons/${person.id}/images`, {
      multipart: { image: { name: `extra${i}.jpg`, mimeType: 'image/jpeg', buffer: FACE }, pose: 'smile' },
    });
    expect(added.ok(), await added.text()).toBe(true);
  }
  return person.id;
}

async function expectNoAxeViolations(page: Page, label: string) {
  // Wait for animations to settle. A cancelled animation rejects `finished` with an AbortError
  // (e.g. when the error summary replaces content mid-transition); that counts as settled too.
  await page.evaluate(() =>
    Promise.all(document.getAnimations().map((a) => a.finished.catch(() => undefined))),
  );
  const results = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  expect(
    results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`),
    label,
  ).toEqual([]);
}

/** Press Tab until the focused element matches `selector` (keyboard-only navigation). */
async function tabTo(page: Page, selector: string, max = 60) {
  for (let i = 0; i < max; i++) {
    await page.keyboard.press('Tab');
    if (await page.evaluate((s) => document.activeElement?.matches(s) ?? false, selector)) return;
  }
  throw new Error(`Tab never reached ${selector}`);
}

adminTest(
  'registering in one tab updates the directory in another tab without a reload',
  async ({ context, browser }, testInfo) => {
    const name = uniqueName('Live Refresh');
    // The directory lists names, so it is a signed-in carer's ([I6] #211).
    const directory = await context.newPage();
    // Wait until the directory's live stream is open, so the registration event cannot be missed.
    const streamOpen = directory.waitForResponse(
      (response) => response.url().endsWith('/api/events') && response.status() === 200,
      { timeout: 20_000 },
    );
    await directory.goto('/app/manage');
    await expect(directory.getByRole('heading', { level: 1, name: 'People' })).toBeVisible();
    await streamOpen;
    await directory.evaluate(() => {
      (window as unknown as { __noReload: boolean }).__noReload = true;
    });

    // Register from a second, signed-out browser: the passcode prompt is part of the flow.
    // An empty storage state: inside a test, newContext would otherwise inherit the admin session.
    const other = await browser.newContext({
      baseURL: testInfo.project.use.baseURL,
      storageState: { cookies: [], origins: [] },
    });
    await recordCsp(other);
    const register = await other.newPage();
    await register.goto('/app/register');
    await register.getByLabel(/Full name/).fill(name);
    await register.getByLabel(/I have this person’s consent/).check();
    await register.getByRole('button', { name: 'Continue' }).click();
    await register.locator('#photo-slot-0').setInputFiles(FACE_PATH);
    await expect(register.getByRole('img', { name: /Frontal pose/ })).toBeVisible();
    await register.getByRole('button', { name: 'Continue' }).click();
    await register.getByRole('button', { name: 'Register 1 photo' }).click();

    // Registering is an admin action: the passcode dialog appears and the request is retried.
    await register.getByLabel('Admin passcode').fill(E2E_PASSCODE);
    await register.getByRole('button', { name: 'Sign in' }).click();
    await expect(register.getByRole('heading', { name: `${name} is registered` })).toBeVisible({
      timeout: 20_000,
    });

    await expect(directory.getByRole('link', { name })).toBeVisible({ timeout: 15_000 });
    expect(await directory.evaluate(() => (window as unknown as { __noReload?: boolean }).__noReload)).toBe(
      true,
    );
    expect(await cspViolations(register)).toEqual([]);
    expect(await cspViolations(directory)).toEqual([]);
    await other.close();
  },
);

test('form errors are announced, summarised and linked to their fields', async ({ page }) => {
  await page.goto('/app/register');
  await page.getByRole('button', { name: 'Continue' }).click();

  const summary = page.getByRole('alert').filter({ hasText: 'There is a problem' });
  await expect(summary).toBeFocused();
  const name = page.getByLabel(/Full name/);
  await expect(name).toHaveAttribute('aria-invalid', 'true');
  await expect(name).toHaveAccessibleDescription(/Enter the person’s name to continue/);
  const consent = page.getByLabel(/I have this person’s consent/);
  await expect(consent).toHaveAccessibleDescription(/Confirm you have this person’s consent/);

  await summary.getByRole('link', { name: /consent/ }).click();
  await expect(consent).toBeFocused();

  // Temporary visitors need a valid number of days.
  await name.fill('Visitor Check');
  await consent.check();
  await page.getByLabel(/Temporary visitor/).check();
  await page.getByLabel(/Delete after/).fill('0');
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByLabel(/Delete after/)).toHaveAccessibleDescription(/from 1 to 365/);

  // Step 2 needs at least one photo.
  await page.getByLabel(/Delete after/).fill('7');
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('heading', { name: 'Reference photos' })).toBeFocused();
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('alert').filter({ hasText: 'Add at least one photo' })).toBeFocused();
});

/** A phone-sized file: a real photo followed by padding that picture decoders ignore. */
const phonePhoto = (name: string) => ({
  name,
  mimeType: 'image/jpeg',
  buffer: Buffer.concat([FACE, Buffer.alloc(3 * 1024 * 1024)]),
});

adminTest('four large phone photos register on both pages', async ({ page }) => {
  await page.goto('/app/register');
  await page.getByLabel(/Full name/).fill(uniqueName('Large Photos'));
  await page.getByLabel(/I have this person’s consent/).check();
  await page.getByRole('button', { name: 'Continue' }).click();
  for (let i = 0; i < 4; i++) await page.locator(`#photo-slot-${i}`).setInputFiles(phonePhoto(`p${i}.jpg`));
  await expect(page.getByText('4 of 4 poses')).toBeVisible();
  await page.getByRole('button', { name: 'Continue' }).click();
  await page.getByRole('button', { name: /^Register 4 photos/ }).click();
  await expect(page.getByText(/Saved with 4 photos/)).toBeVisible({ timeout: 20_000 });

  await page.goto('/register');
  await page.locator('#person-name').fill(uniqueName('Large Classic'));
  await page.locator('#consent-checkbox').check();
  await page.getByRole('button', { name: 'Continue to photos' }).click();
  const inputs = ['#person-image', '#person-image-left', '#person-image-right', '#person-image-smile'];
  for (const input of inputs) await page.locator(input).setInputFiles(phonePhoto('p.jpg'));
  await expect(page.locator('#coverage-badge')).toHaveText('4 of 4 poses');
  await page.getByRole('button', { name: 'Review', exact: true }).click();
  await page.locator('#submit-btn').click();
  await expect(page.locator('#feedback-success-text')).toContainText('4 photos', { timeout: 20_000 });
});

test('the camera studio captures poses from the camera', async ({ page }) => {
  await page.goto('/app/register');
  await page.getByLabel(/Full name/).fill(uniqueName('Camera'));
  await page.getByLabel(/I have this person’s consent/).check();
  await page.getByRole('button', { name: 'Continue' }).click();

  await page.getByRole('button', { name: 'Camera for the frontal pose' }).click();
  const studio = page.getByRole('dialog', { name: 'Camera studio' });
  const capture = studio.getByRole('button', { name: 'Capture frontal' });
  await expect(capture).toBeEnabled({ timeout: 15_000 });
  await capture.click();
  // The studio moves on to the next empty pose.
  await expect(studio.getByRole('button', { name: 'Capture slight left' })).toBeVisible();
  await expect(studio.getByRole('status')).toContainText('1 of 4 poses captured');
  await page.keyboard.press(' ');
  await expect(studio.getByRole('button', { name: 'Capture slight right' })).toBeVisible();
  await studio.getByRole('button', { name: 'Done' }).click();

  await expect(page.getByText('2 of 4 poses')).toBeVisible();
  await expect(page.getByRole('img', { name: /Frontal pose, from the camera/ })).toBeVisible();
  await page.getByRole('button', { name: 'Continue' }).click();
  await expect(page.getByRole('button', { name: 'Register 2 photos' })).toBeVisible();
  expect(await cspViolations(page)).toEqual([]);
});

adminTest('a profile can be renamed, lose a photo and be deleted', async ({ page }) => {
  const name = uniqueName('Profile');
  const id = await createPerson(page.request, name, 2);

  await page.goto(`/app/person/${id}`);
  await expect(page.getByRole('heading', { level: 1, name })).toBeVisible();
  await expect(page).toHaveTitle(`${name} | AARVI`);
  await expect(page.getByText('2 of 5')).toBeVisible();

  const renamed = `${name} Renamed`;
  await page.getByRole('button', { name: 'Edit name' }).click();
  const nameField = page.getByRole('dialog', { name: 'Edit name' }).getByLabel(/Full name/);
  await nameField.fill(renamed);
  await page.getByRole('button', { name: 'Save name' }).click();
  await expect(page.getByRole('heading', { level: 1, name: renamed })).toBeVisible();

  await page.getByRole('button', { name: `Delete photo 2 of ${renamed}` }).click();
  await page.getByRole('button', { name: 'Delete photo' }).click();
  await expect(page.getByText('1 of 5')).toBeVisible();

  await page.getByRole('button', { name: 'Consent certificate' }).click();
  await expect(page.getByRole('dialog', { name: 'Consent certificate' })).toContainText(`CERT-BIO-${id}-`);
  await page.keyboard.press('Escape');

  // Removal asks in place; Keep takes focus first so Enter never removes by accident.
  await page.getByRole('button', { name: `Remove ${renamed}`, exact: true }).click();
  await expect(page.getByRole('button', { name: 'Keep' })).toBeFocused();
  await page.getByRole('button', { name: 'Remove', exact: true }).click();
  await expect(page).toHaveURL(/\/app\/manage$/);
  await expect(page.getByRole('heading', { level: 1, name: 'People' })).toBeVisible();
  await expect(page.getByRole('link', { name: renamed })).toHaveCount(0);
});

adminTest('the directory searches, filters, sorts and remembers grid or list', async ({ page }) => {
  const name = uniqueName('Directory Zeta');
  await createPerson(page.request, name);
  await page.goto('/app/manage');

  await page.getByLabel('Search by name').fill(name);
  await expect(page.getByRole('list', { name: 'People' }).getByRole('listitem')).toHaveCount(1);
  await page
    .getByRole('group', { name: 'Show' })
    .getByRole('button', { name: /^Visitors/ })
    .click();
  await expect(page.getByText('No people match')).toBeVisible();
  await page.getByRole('button', { name: 'Clear search and filter' }).click();
  await page.getByLabel('Sort by').selectOption('name-desc');

  await page.getByRole('button', { name: 'List' }).click();
  await expect(page.getByRole('button', { name: 'List' })).toHaveAttribute('aria-pressed', 'true');
  await page.reload();
  await expect(page.getByRole('button', { name: 'List' })).toHaveAttribute('aria-pressed', 'true');
});

adminTest('registration works with the keyboard alone', async ({ page }) => {
  const name = uniqueName('Keyboard');
  await page.goto('/app/register');
  await expect(page.getByRole('heading', { level: 1, name: 'Introduce someone' })).toBeVisible();

  await tabTo(page, '#register-name');
  await page.keyboard.type(name);
  await tabTo(page, '#register-consent');
  await page.keyboard.press('Space');
  await tabTo(page, 'button[type="submit"]');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Reference photos' })).toBeFocused();

  const chooser = page.waitForEvent('filechooser');
  await tabTo(page, '#photo-slot-0');
  await page.keyboard.press('Space');
  await (await chooser).setFiles(FACE_PATH);
  await expect(page.getByText('1 of 4 poses')).toBeVisible();
  await tabTo(page, 'button[type="submit"]');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: 'Review & register' })).toBeFocused();
  await tabTo(page, 'button[type="submit"]');
  await page.keyboard.press('Enter');
  await expect(page.getByRole('heading', { name: `${name} is registered` })).toBeFocused({ timeout: 20_000 });
});

for (const theme of ['dark', 'light'] as const) {
  adminTest(
    `people pages have no axe violations at 375, 768 and 1280 px, ${theme} theme`,
    async ({ page }) => {
      await page.addInitScript((t) => {
        localStorage.setItem('theme-preference', t);
      }, theme);
      const id = await createPerson(page.request, uniqueName('Axe'));
      for (const width of [375, 768, 1280]) {
        await page.setViewportSize({ width, height: 900 });

        await page.goto('/app/register');
        await expect(page.getByRole('heading', { level: 1, name: 'Introduce someone' })).toBeVisible();
        await page.getByRole('button', { name: 'Continue' }).click();
        await expectNoAxeViolations(page, `register step 1 with errors @${width}`);
        await page.getByLabel(/Full name/).fill('Axe Check');
        await page.getByLabel(/I have this person’s consent/).check();
        await page.getByRole('button', { name: 'Continue' }).click();
        await page.locator('#photo-slot-0').setInputFiles(FACE_PATH);
        await expect(page.getByText('1 of 4 poses')).toBeVisible();
        await expectNoAxeViolations(page, `register step 2 @${width}`);

        await page.goto('/app/manage');
        await expect(page.getByRole('list', { name: 'People' })).toBeVisible();
        await expectNoAxeViolations(page, `manage @${width}`);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
          true,
        );

        await page.goto(`/app/person/${id}`);
        await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
        await expectNoAxeViolations(page, `person @${width}`);
        expect(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth)).toBe(
          true,
        );
      }
    },
  );
}
