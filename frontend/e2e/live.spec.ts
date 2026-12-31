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

test('does not identify an enrolled person from a static camera image', async ({ page }) => {
  const errors: string[] = [];
  page.on('pageerror', (e) => errors.push(e.message));
  await ensureEnrolled(page);
  await startCamera(page);

  const verify = page.waitForResponse((response) => response.url().endsWith('/api/liveness/verify'));
  const recognizeRequests: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/api/recognize')) recognizeRequests.push(request.url());
  });
  await page.getByRole('button', { name: "Who's here?" }).click();

  expect((await (await verify).json()).verified).toBe(false);
  const answer = page.getByRole('region', { name: 'Answer' });
  await expect(answer).toContainText('Live check not confirmed');
  await expect(answer).not.toContainText(PERSON);
  expect(recognizeRequests).toEqual([]);

  expect(await page.evaluate(() => (window as unknown as { __csp: string[] }).__csp)).toEqual([]);
  expect(errors).toEqual([]);
});

test('continuous mode keeps liveness requests serial and never recognizes a static feed', async ({
  page,
}) => {
  await ensureEnrolled(page);
  await startCamera(page);

  let inFlight = 0;
  let maxInFlight = 0;
  let sent = 0;
  let recognizeSent = 0;
  const streamIds = new Set<string>();
  const isLivenessOrRecognize = (url: string) =>
    /\/api\/liveness\/(challenge|verify)$/.test(url) || url.endsWith('/api/recognize');
  page.on('request', (r) => {
    if (!isLivenessOrRecognize(r.url())) return;
    sent++;
    if (r.url().endsWith('/api/recognize')) recognizeSent++;
    if (r.url().endsWith('/api/liveness/challenge')) {
      const body = r.postDataJSON() as { stream_id?: string };
      if (body.stream_id) streamIds.add(body.stream_id);
    }
    inFlight++;
    maxInFlight = Math.max(maxInFlight, inFlight);
  });
  const done = (url: string) => {
    if (isLivenessOrRecognize(url)) inFlight--;
  };
  page.on('requestfinished', (r) => done(r.url()));
  page.on('requestfailed', (r) => done(r.url()));

  const verify = page.waitForResponse((response) => response.url().endsWith('/api/liveness/verify'));
  await page.getByRole('switch', { name: /Keep watching/ }).check();
  await expect(page.getByText('Keep watching is on').first()).toBeVisible();
  expect((await (await verify).json()).verified).toBe(false);
  await expect(page.getByRole('region', { name: 'Answer' })).toContainText('Live check not confirmed');
  await page.getByRole('switch', { name: /Keep watching/ }).uncheck();

  expect(sent).toBeGreaterThanOrEqual(2);
  expect(maxInFlight).toBe(1);
  expect(recognizeSent).toBe(0);
  expect(streamIds.size).toBe(1);
});

test('classic Live Vision shows a rejected live check without a stale identity', async ({ page }) => {
  const recognizeRequests: string[] = [];
  page.on('request', (request) => {
    if (request.url().endsWith('/api/recognize')) recognizeRequests.push(request.url());
  });
  await page.goto('/live');
  await page.locator('#start-camera').click();
  await page.waitForFunction(() => {
    const video = document.querySelector('video');
    return !!video && video.videoWidth > 0 && video.readyState >= 2;
  });
  await page.locator('#result-person').evaluate((element) => {
    element.textContent = 'E2E Sample Person';
  });

  const verify = page.waitForResponse((response) => response.url().endsWith('/api/liveness/verify'));
  await page.locator('#live-recognition-toggle').check();
  expect((await (await verify).json()).verified).toBe(false);
  await expect(page.locator('#result-person')).toContainText('Live check not confirmed');
  await expect(page.locator('#result-person')).not.toContainText('E2E Sample Person');
  await expect(page.locator('#recognition-mode-badge')).toContainText('Live check not confirmed');
  expect(recognizeRequests).toEqual([]);
});

/**
 * The fake camera shows a still photo, which the real server rightly rejects. To test what follows a
 * passed check, answer as the server does: the name is confirmed on the second agreeing frame.
 */
async function answerAsVerified(page: Page) {
  let frames = 0;
  await page.route('**/api/liveness/verify', (route) => {
    const body = route.request().postDataJSON() as { frames: string[] };
    expect(body.frames).toHaveLength(10);
    return route.fulfill({ json: { status: 'ok', verified: true, expires_in_seconds: 8 } });
  });
  await page.route('**/api/recognize', (route) => {
    frames++;
    const confirmed = frames >= 2;
    return route.fulfill({
      json: {
        status: 'ok',
        faces_count: 1,
        faces: [
          {
            box: { x: 10, y: 10, width: 100, height: 100 },
            status: 'recognized',
            person_id: 1,
            name: PERSON,
            similarity: 0.9,
            expression: null,
            confirmation: {
              state: confirmed ? 'confirmed' : 'pending',
              person_id: confirmed ? 1 : null,
              name: confirmed ? PERSON : null,
              frames_agreeing: Math.min(frames, 2),
              frames_required: 2,
            },
          },
        ],
        liveness: { status: 'verified' },
        processing_time_ms: 5,
      },
    });
  });
  return () => frames;
}

test('one scan names a verified person', async ({ page }) => {
  await startCamera(page);
  const framesSent = await answerAsVerified(page);
  await page.getByRole('button', { name: "Who's here?" }).click();
  await expect(page.getByRole('region', { name: 'Answer' })).toContainText(PERSON, { timeout: 15_000 });
  expect(framesSent()).toBe(2);
});

test('classic Live Vision: one scan names a verified person', async ({ page }) => {
  const framesSent = await answerAsVerified(page);
  await page.goto('/live');
  await page.locator('#start-camera').click();
  await page.waitForFunction(() => {
    const video = document.querySelector('video');
    return !!video && video.videoWidth > 0 && video.readyState >= 2;
  });
  await page.locator('#recognize-btn').click();
  // Only what the server checks is asked for: a head turn or a smile, never a blink.
  await expect(page.locator('#latest-announcement-text')).toHaveText(
    /^Please (turn your head|relax your face)/,
  );
  await expect(page.locator('#result-person')).toContainText(PERSON, { timeout: 15_000 });
  expect(framesSent()).toBe(2);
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

test('keyboard: Space starts a live challenge and M mutes when no control has focus', async ({ page }) => {
  await ensureEnrolled(page);
  await startCamera(page);
  await page.locator('h1').focus();
  const challenge = page.waitForRequest((r) => r.url().endsWith('/api/liveness/challenge'));
  await page.keyboard.press('Space');
  await challenge;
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
