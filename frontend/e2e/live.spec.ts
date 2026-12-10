import { readFileSync } from 'node:fs';
import { join } from 'node:path';

import AxeBuilder from '@axe-core/playwright';
import { expect, test, type Page } from '@playwright/test';

import { E2E_PASSCODE } from './constants';

/**
 * Live Vision against the real Flask app and the real OpenCV pipeline. Chrome's
 * fake camera shows tests/data/sample_face.jpg (see playwright.config.ts).
 */

const PERSON = 'E2E Sample Person';
const FACE = readFileSync(join(import.meta.dirname, '..', '..', 'tests', 'data', 'sample_face.jpg'));

/** Register the sample face once, through the real API, as an admin with consent. */
async function ensureEnrolled(page: Page) {
  const login = await page.request.post('/api/auth/login', { data: { passcode: E2E_PASSCODE } });
  expect(login.ok()).toBe(true);
  const people = (await (await page.request.get('/api/persons')).json()) as { persons: { name: string }[] };
  if (people.persons.some((p) => p.name === PERSON)) return;
  const created = await page.request.post('/api/persons', {
    multipart: {
      name: PERSON,
      consent: 'true',
      images: { name: 'face.jpg', mimeType: 'image/jpeg', buffer: FACE },
    },
  });
  expect(created.status(), await created.text()).toBe(201);
}

async function startCamera(page: Page) {
  await page.goto('/app/live');
  await page.getByRole('button', { name: 'Start camera' }).click();
  await expect(page.getByText('Camera is on', { exact: true })).toBeVisible();
  // Wait until the video has real frames.
  await page.waitForFunction(() => {
    const video = document.querySelector('video');
    return !!video && video.videoWidth > 0 && video.readyState >= 2;
  });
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

test('recognises an enrolled person from the camera and says their name', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await ensureEnrolled(page);
  await startCamera(page);

  await page.getByRole('button', { name: "Who's here?" }).click();

  // The answer card names them in big type.
  await expect(page.getByRole('region', { name: 'Answer' })).toContainText(PERSON, { timeout: 15_000 });
  // Details and the voice panel are behind More.
  await page.getByRole('button', { name: 'More' }).click();
  const results = page.getByRole('region', { name: 'Recognition' });
  await expect(results.getByText(new RegExp(`${PERSON} \\(\\d+%\\)`)).first()).toBeVisible({
    timeout: 15_000,
  });
  await expect(results.getByText('Person matched')).toBeVisible();
  // The voice panel shows what was announced, in the classic wording.
  const voice = page.getByRole('region', { name: 'Voice feedback' });
  await expect(voice.getByText(new RegExp(`^Recognized ${PERSON}`))).toBeVisible();

  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(errors).toEqual([]);
});

test('continuous mode never has more than one recognition request in flight', async ({ page }) => {
  await ensureEnrolled(page);
  await startCamera(page);

  let inFlight = 0;
  let maxInFlight = 0;
  let sent = 0;
  const isRecognize = (url: string) => url.endsWith('/api/recognize');
  page.on('request', (r) => {
    if (!isRecognize(r.url())) return;
    sent++;
    inFlight++;
    maxInFlight = Math.max(maxInFlight, inFlight);
  });
  const done = (url: string) => {
    if (isRecognize(url)) inFlight--;
  };
  page.on('requestfinished', (r) => done(r.url()));
  page.on('requestfailed', (r) => done(r.url()));

  await page.getByRole('switch', { name: /Keep watching/ }).check();
  await expect(page.getByText('Keep watching is on').first()).toBeVisible();
  await page.waitForTimeout(6000);
  await page.getByRole('switch', { name: /Keep watching/ }).uncheck();

  expect(sent).toBeGreaterThanOrEqual(3);
  expect(maxInFlight).toBe(1);
});

test('continuous mode confirms a name over frames before showing it (#92)', async ({ page }) => {
  await ensureEnrolled(page);
  await startCamera(page);

  const streamIds = new Set<string>();
  const states: string[] = [];
  page.on('request', (r) => {
    if (!r.url().endsWith('/api/recognize')) return;
    const body = r.postDataJSON() as { stream_id?: string };
    if (body.stream_id) streamIds.add(body.stream_id);
  });
  page.on('response', async (r) => {
    if (!r.url().endsWith('/api/recognize') || r.status() !== 200) return;
    const data = (await r.json()) as { faces?: { confirmation?: { state: string } }[] };
    const state = data.faces?.[0]?.confirmation?.state;
    if (state) states.push(state);
  });

  await page.getByRole('switch', { name: /Keep watching/ }).check();
  await expect(page.getByRole('region', { name: 'Answer' })).toContainText(PERSON, { timeout: 15_000 });
  await page.getByRole('switch', { name: /Keep watching/ }).uncheck();

  // One stream id for the session; the first frame is pending, a later one confirms.
  expect(streamIds.size).toBe(1);
  expect(states[0]).toBe('pending');
  expect(states).toContain('confirmed');
});

test('stopping the camera releases it and clears the results', async ({ page }) => {
  await startCamera(page);
  await page.getByRole('button', { name: 'Stop camera' }).click();
  await expect(page.getByText('Camera is off', { exact: true }).first()).toBeVisible();
  const tracksLive = await page.evaluate(() => {
    const video = document.querySelector('video');
    return video?.srcObject instanceof MediaStream
      ? video.srcObject.getTracks().some((t) => t.readyState === 'live')
      : false;
  });
  expect(tracksLive).toBe(false);
  await expect(page.getByRole('button', { name: "Who's here?" })).toBeDisabled();
});

test('keyboard: Space scans and M mutes when no control has focus', async ({ page }) => {
  await ensureEnrolled(page);
  await startCamera(page);
  await page.locator('h1').focus();
  const scan = page.waitForRequest((r) => r.url().endsWith('/api/recognize'));
  await page.keyboard.press('Space');
  await scan;
  await page.keyboard.press('m');
  await expect(page.getByRole('button', { name: 'Mute voice' })).toHaveAttribute('aria-pressed', 'true');
});

test('on-device blink detection loads its worker under the CSP', async ({ page }) => {
  await startCamera(page);
  await page.getByRole('button', { name: 'More' }).click();
  await page.getByText('Eye blink detection').click();
  await page.getByRole('switch', { name: 'Detect blinks on this device' }).check();
  await expect(
    page.getByText(/Blink detection is active|Detecting on this device|No face in view/),
  ).toBeVisible({
    timeout: 20_000,
  });
  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
});

test('Live Vision with the camera on has no axe violations (dark and light)', async ({ page }) => {
  for (const theme of ['dark', 'light'] as const) {
    await page.addInitScript((t) => {
      localStorage.setItem('theme-preference', t);
    }, theme);
    await startCamera(page);
    await page.evaluate(() => Promise.all(document.getAnimations().map((a) => a.finished)));
    const results = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa', 'wcag22aa'])
      .analyze();
    expect(
      results.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).join(', ')}`),
      theme,
    ).toEqual([]);
    await page.getByRole('button', { name: 'Stop camera' }).click();
  }
});
