import { afterEach, describe, expect, it, vi } from 'vitest';
import { z } from 'zod';

import { apiError, json, mockFetch } from '@/test/fetchMock';

import { ApiError, apiDownload, apiRequest, retryDelay, setAdminPrompt, shouldRetry } from './client';

const okSchema = z.object({ status: z.literal('ok'), value: z.number() });

afterEach(() => {
  setAdminPrompt(null);
  vi.unstubAllGlobals();
});

describe('apiRequest', () => {
  it('returns data validated against the schema', async () => {
    mockFetch({ 'GET /api/thing': () => json({ status: 'ok', value: 3, extra: 'ignored' }) });
    await expect(apiRequest('/api/thing', { schema: okSchema })).resolves.toEqual({ status: 'ok', value: 3 });
  });

  it('rejects a response that does not match the schema', async () => {
    mockFetch({ 'GET /api/thing': () => json({ status: 'ok', value: 'three' }) });
    const error = await apiRequest('/api/thing', { schema: okSchema }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).options.invalidResponse).toBe(true);
  });

  it('maps the API error envelope to ApiError with the server message', async () => {
    mockFetch({ 'GET /api/thing': () => apiError(404, 'Person not found') });
    await expect(apiRequest('/api/thing', { schema: okSchema })).rejects.toMatchObject({
      name: 'ApiError',
      status: 404,
      message: 'Person not found',
    });
  });

  it('gives a plain message when the server sends no envelope', async () => {
    mockFetch({ 'GET /api/thing': () => new Response('<html>oops</html>', { status: 502 }) });
    await expect(apiRequest('/api/thing', { schema: okSchema })).rejects.toMatchObject({
      status: 502,
      message: 'AARVI could not complete the request. Try again in a moment.',
    });
  });

  it('reports an unreachable server as status 0', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(() => Promise.reject(new TypeError('Failed to fetch'))),
    );
    await expect(apiRequest('/api/thing', { schema: okSchema })).rejects.toMatchObject({ status: 0 });
  });

  it('sends JSON bodies with a JSON content type and same-origin credentials', async () => {
    const { fn } = mockFetch({ 'POST /api/thing': () => json({ status: 'ok', value: 1 }) });
    await apiRequest('/api/thing', { method: 'POST', body: { a: 1 }, schema: okSchema });
    const init = fn.mock.calls[0]![1]!;
    expect(init.credentials).toBe('same-origin');
    expect((init.headers as Record<string, string>)['Content-Type']).toBe('application/json');
    expect(init.body).toBe('{"a":1}');
  });

  it('on an admin 403, prompts for the passcode and retries once', async () => {
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    const { fn } = mockFetch({
      'DELETE /api/history': [
        () => apiError(403, 'Admin authorization required'),
        () => json({ status: 'ok', value: 9 }),
      ],
    });
    await expect(apiRequest('/api/history', { method: 'DELETE', schema: okSchema })).resolves.toMatchObject({
      value: 9,
    });
    expect(prompt).toHaveBeenCalledOnce();
    expect(fn).toHaveBeenCalledTimes(2);
  });

  it('does not retry when the user cancels the passcode prompt', async () => {
    setAdminPrompt(() => Promise.resolve(false));
    const { fn } = mockFetch({ 'DELETE /api/history': () => apiError(403, 'Admin authorization required') });
    await expect(apiRequest('/api/history', { method: 'DELETE', schema: okSchema })).rejects.toMatchObject({
      status: 403,
    });
    expect(fn).toHaveBeenCalledOnce();
  });

  it('on an API-key 401, prompts for the key and retries ([H6] #80)', async () => {
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    const { fn } = mockFetch({
      'GET /api/persons': [
        () => apiError(401, 'Unauthorized.', { reason: 'api_key_required' }),
        () => json({ status: 'ok', value: 2 }),
      ],
    });
    await expect(apiRequest('/api/persons', { schema: okSchema })).resolves.toMatchObject({ value: 2 });
    expect(prompt).toHaveBeenCalledExactlyOnceWith('key');
    expect(fn).toHaveBeenCalledTimes(2);
  });

  it('asks for the key, then the passcode, and never the same sign-in twice', async () => {
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    const { fn } = mockFetch({
      'DELETE /api/history': [
        () => apiError(401, 'Unauthorized.', { reason: 'api_key_required' }),
        () => apiError(403, 'Admin authorization required'),
        () => apiError(403, 'Admin authorization required'),
      ],
    });
    await expect(apiRequest('/api/history', { method: 'DELETE', schema: okSchema })).rejects.toMatchObject({
      status: 403,
    });
    expect(prompt.mock.calls).toEqual([['key'], ['admin']]);
    expect(fn).toHaveBeenCalledTimes(3);
  });

  it('does not prompt for a plain 401 without the api_key_required reason', async () => {
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    mockFetch({ 'POST /api/auth/key': () => apiError(401, 'Invalid API key.') });
    await expect(apiRequest('/api/auth/key', { method: 'POST', schema: okSchema })).rejects.toMatchObject({
      status: 401,
    });
    expect(prompt).not.toHaveBeenCalled();
  });

  it('never prompts for a cross-site (csrf_failed) rejection', async () => {
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    mockFetch({
      'POST /api/x': () => apiError(403, 'Cross-site request rejected.', { reason: 'csrf_failed' }),
    });
    const error = (await apiRequest('/api/x', { method: 'POST', schema: okSchema }).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(error.options.reason).toBe('csrf_failed');
    expect(error.needsAdmin).toBe(false);
    expect(prompt).not.toHaveBeenCalled();
  });

  it('reads Retry-After from a 429', async () => {
    mockFetch({
      'POST /api/recognize': () => apiError(429, 'Too many requests', {}, { 'Retry-After': '3' }),
    });
    const error = (await apiRequest('/api/recognize', { method: 'POST', schema: okSchema }).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(error.isRateLimited).toBe(true);
    expect(error.isBusy).toBe(true);
    expect(error.options.retryAfter).toBe(3);
  });

  it('treats 503 recognition_busy as busy, but not other 503s (#148)', async () => {
    mockFetch({
      'POST /api/recognize': [
        () => apiError(503, 'AARVI is busy.', { reason: 'recognition_busy' }, { 'Retry-After': '1' }),
        () => apiError(503, 'Model not loaded.'),
      ],
    });
    const busy = (await apiRequest('/api/recognize', { method: 'POST', schema: okSchema }).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(busy.isBusy).toBe(true);
    expect(busy.isRateLimited).toBe(false);
    expect(busy.options.retryAfter).toBe(1);

    const down = (await apiRequest('/api/recognize', { method: 'POST', schema: okSchema }).catch(
      (e: unknown) => e,
    )) as ApiError;
    expect(down.isBusy).toBe(false);
  });
});

describe('query retry policy', () => {
  it('does not retry client errors, but retries 429, 5xx and network failures', () => {
    expect(shouldRetry(0, new ApiError('nope', 400))).toBe(false);
    expect(shouldRetry(0, new ApiError('nope', 403, { code: 403 }))).toBe(false);
    expect(shouldRetry(0, new ApiError('slow down', 429))).toBe(true);
    expect(shouldRetry(0, new ApiError('down', 503))).toBe(true);
    expect(shouldRetry(0, new ApiError('offline', 0))).toBe(true);
    expect(shouldRetry(2, new ApiError('down', 503))).toBe(false);
  });

  it('waits Retry-After seconds when the server sent it, else backs off', () => {
    expect(retryDelay(1, new ApiError('slow down', 429, { retryAfter: 4 }))).toBe(4000);
    expect(retryDelay(1, new ApiError('down', 503))).toBe(2000);
    expect(retryDelay(10, new ApiError('down', 503))).toBe(10_000);
  });
});

describe('apiDownload', () => {
  const zip = (headers: Record<string, string> = {}) =>
    new Response('PK', { status: 200, headers: { 'Content-Type': 'application/zip', ...headers } });

  it('returns the file and the server-supplied name without any path', async () => {
    mockFetch({
      'GET /api/database/export': () =>
        zip({ 'Content-Disposition': 'attachment; filename="../backup_2026.zip"' }),
    });
    const download = await apiDownload('/api/database/export', { fallbackName: 'backup.zip' });
    expect(download.filename).toBe('.._backup_2026.zip');
    expect(await download.blob.text()).toBe('PK');
  });

  it('strips paths from an encoded filename* too', async () => {
    mockFetch({
      'GET /api/database/export': () =>
        zip({ 'Content-Disposition': "attachment; filename*=UTF-8''..%2F..%2Fevil%20backup.zip" }),
    });
    const download = await apiDownload('/api/database/export', { fallbackName: 'backup.zip' });
    expect(download.filename).toBe('.._.._evil backup.zip');
  });

  it('falls back to the given name when the server sends none', async () => {
    mockFetch({ 'GET /api/database/export': () => zip() });
    await expect(apiDownload('/api/database/export', { fallbackName: 'backup.zip' })).resolves.toMatchObject({
      filename: 'backup.zip',
    });
  });

  it('asks for the admin passcode on a 403 and retries once', async () => {
    const { fn } = mockFetch({
      'GET /api/database/export': [() => apiError(403, 'Admin authorization required'), () => zip()],
    });
    const prompt = vi.fn(() => Promise.resolve(true));
    setAdminPrompt(prompt);
    await apiDownload('/api/database/export', { fallbackName: 'backup.zip' });
    expect(prompt).toHaveBeenCalledOnce();
    expect(fn).toHaveBeenCalledTimes(2);
  });

  it('throws the API error when the export fails', async () => {
    mockFetch({ 'GET /api/database/export': () => apiError(500, 'Failed to generate database backup.') });
    await expect(apiDownload('/api/database/export', { fallbackName: 'b.zip' })).rejects.toMatchObject({
      status: 500,
      message: 'Failed to generate database backup.',
    });
  });
});
