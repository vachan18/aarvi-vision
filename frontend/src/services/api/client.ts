import type { z } from 'zod';

import { errorEnvelopeSchema } from './schemas';

/**
 * Typed client for AARVI's Flask API. Every response is validated with a Zod
 * schema at the boundary, so components only ever see data of the declared shape.
 */

const API_BASE = (import.meta.env.VITE_API_BASE ?? '').replace(/\/$/, '');

export class ApiError extends Error {
  override readonly name = 'ApiError';
  constructor(
    message: string,
    readonly status: number,
    readonly options: {
      /** Error code from the API envelope (usually equal to the HTTP status). */
      code?: number;
      /** Machine-readable reason, e.g. "csrf_failed". */
      reason?: string;
      /** Seconds from a Retry-After header (429, 503). */
      retryAfter?: number;
      /** True when the server answered but the body did not match the expected schema. */
      invalidResponse?: boolean;
    } = {},
  ) {
    super(message);
  }

  /** An admin-only action without an admin session (and not a cross-site rejection). */
  get needsAdmin(): boolean {
    return this.status === 403 && this.options.code === 403 && this.options.reason !== 'csrf_failed';
  }

  get isRateLimited(): boolean {
    return this.status === 429;
  }
}

/** Called on an admin 403. Resolves true once the user has signed in, false if they cancelled. */
export type AdminPrompt = () => Promise<boolean>;
let adminPrompt: AdminPrompt | null = null;

/** The auth provider registers the passcode dialog here; returns an unregister function. */
export function setAdminPrompt(prompt: AdminPrompt | null): () => void {
  adminPrompt = prompt;
  return () => {
    if (adminPrompt === prompt) adminPrompt = null;
  };
}

export interface RequestOptions<T> {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** JSON body (serialised) or FormData (sent as multipart). */
  body?: unknown;
  schema: z.ZodType<T>;
  signal?: AbortSignal;
  /** Prompt for the admin passcode on a 403 and retry once (default true). */
  promptForAdmin?: boolean;
}

function parseRetryAfter(value: string | null): number | undefined {
  if (!value) return undefined;
  const seconds = Number(value);
  if (Number.isFinite(seconds) && seconds >= 0) return seconds;
  const date = Date.parse(value);
  return Number.isNaN(date) ? undefined : Math.max(0, Math.ceil((date - Date.now()) / 1000));
}

async function readJson(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return undefined;
  try {
    return JSON.parse(text) as unknown;
  } catch {
    return undefined;
  }
}

async function toApiError(response: Response): Promise<ApiError> {
  const retryAfter = parseRetryAfter(response.headers.get('Retry-After'));
  const parsed = errorEnvelopeSchema.safeParse(await readJson(response));
  if (parsed.success) {
    const { code, message, reason } = parsed.data.error;
    return new ApiError(message, response.status, {
      code,
      ...(reason !== undefined && { reason }),
      ...(retryAfter !== undefined && { retryAfter }),
    });
  }
  const fallback =
    response.status >= 500
      ? 'AARVI could not complete the request. Try again in a moment.'
      : `Request failed (${response.status}).`;
  return new ApiError(fallback, response.status, {
    code: response.status,
    ...(retryAfter !== undefined && { retryAfter }),
  });
}

async function send(path: string, options: RequestOptions<unknown>): Promise<Response> {
  const headers: Record<string, string> = { Accept: 'application/json' };
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  try {
    return await fetch(`${API_BASE}${path}`, {
      method: options.method ?? 'GET',
      headers,
      body: body ?? null,
      credentials: 'same-origin',
      signal: options.signal ?? null,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError('Cannot reach AARVI. Check that it is running and your connection is up.', 0);
  }
}

/** Call the API and validate the JSON response. Throws ApiError on failure. */
export async function apiRequest<T>(path: string, options: RequestOptions<T>): Promise<T> {
  let response = await send(path, options);

  if (!response.ok) {
    let error = await toApiError(response);
    if (error.needsAdmin && options.promptForAdmin !== false && adminPrompt) {
      const signedIn = await adminPrompt();
      if (!signedIn) throw error;
      response = await send(path, options);
      if (!response.ok) {
        error = await toApiError(response);
        throw error;
      }
    } else {
      throw error;
    }
  }

  const parsed = options.schema.safeParse(await readJson(response));
  if (!parsed.success) {
    throw new ApiError('AARVI sent an unexpected response.', response.status, { invalidResponse: true });
  }
  return parsed.data;
}

/** TanStack Query retry policy: retry network failures and 5xx briefly; never 4xx except 429. */
export function shouldRetry(failureCount: number, error: unknown): boolean {
  if (!(error instanceof ApiError)) return failureCount < 2;
  if (error.isRateLimited) return failureCount < 3;
  if (error.status === 0 || error.status >= 500) return failureCount < 2;
  return false;
}

/** Wait Retry-After when the server sent one, otherwise exponential backoff capped at 10 s. */
export function retryDelay(failureCount: number, error: unknown): number {
  if (error instanceof ApiError && error.options.retryAfter !== undefined) {
    return error.options.retryAfter * 1000;
  }
  return Math.min(1000 * 2 ** failureCount, 10_000);
}
