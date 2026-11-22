import { vi } from 'vitest';

type Handler = (init: RequestInit | undefined, url: string) => Response | Promise<Response>;

export function json(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

export function apiError(code: number, message: string, extra: Record<string, unknown> = {}, headers = {}) {
  return json({ status: 'error', error: { code, message, ...extra } }, code, headers);
}

/**
 * Test double for fetch: routes "METHOD /path" to handlers (a handler list is
 * consumed in order, the last one repeats). Unknown routes fail the test loudly.
 */
export function mockFetch(routes: Record<string, Handler | Handler[]>) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const counters = new Map<string, number>();
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === 'string' ? input : input instanceof URL ? input.href : input.url;
    const path = url.replace(/^https?:\/\/[^/]+/, '');
    const method = (init?.method ?? 'GET').toUpperCase();
    const key = `${method} ${path.split('?')[0]}`;
    calls.push({ method, path, body: typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body });
    const entry = routes[key];
    if (!entry) throw new Error(`Unexpected request in test: ${key}`);
    const list = Array.isArray(entry) ? entry : [entry];
    const index = counters.get(key) ?? 0;
    counters.set(key, index + 1);
    const handler = list[Math.min(index, list.length - 1)]!;
    return handler(init, url);
  });
  vi.stubGlobal('fetch', fn);
  return { fn, calls };
}
