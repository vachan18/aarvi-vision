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

  /** The server needs the API key and this browser has no key session ([H6] #80). */
  get needsApiKey(): boolean {
    return this.status === 401 && this.options.reason === 'api_key_required';
  }

  get isRateLimited(): boolean {
    return this.status === 429;
  }

  /** Rate-limited, or the recognition queue is full (503 recognition_busy, #148): wait and resend. */
  get isBusy(): boolean {
    return this.isRateLimited || (this.status === 503 && this.options.reason === 'recognition_busy');
  }

  /** The sign-in that would fix this error, if any. */
  get signInKind(): SignInKind | null {
    if (this.needsApiKey) return 'key';
    if (this.needsAdmin) return 'admin';
    return null;
  }
}

/** "admin": the admin passcode. "key": the API key. */
export type SignInKind = 'admin' | 'key';

/** Called on an admin 403 or API-key 401. Resolves true once signed in, false if cancelled. */
export type AdminPrompt = (kind: SignInKind) => Promise<boolean>;
let adminPrompt: AdminPrompt | null = null;

/** The auth provider registers the passcode dialog here; returns an unregister function. */
export function setAdminPrompt(prompt: AdminPrompt | null): () => void {
  adminPrompt = prompt;
  return () => {
    if (adminPrompt === prompt) adminPrompt = null;
  };
}

/** Why a change is not (fully) in the outside copy: header X-AARVI-Backup. */
export type BackupWarning = 'pending' | 'partial';
let onBackupWarning: ((warning: BackupWarning) => void) | null = null;

/** The auth provider shows the warning; returns an unregister function. */
export function setBackupWarning(handler: (warning: BackupWarning) => void): () => void {
  onBackupWarning = handler;
  return () => {
    if (onBackupWarning === handler) onBackupWarning = null;
  };
}

export interface RequestOptions<T> {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE';
  /** JSON body (serialised) or FormData (sent as multipart). */
  body?: unknown;
  schema: z.ZodType<T>;
  signal?: AbortSignal;
  /** Prompt for the admin passcode (403) or API key (401) and retry (default true). */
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

async function send(path: string, options: Omit<RequestOptions<unknown>, 'schema'>): Promise<Response> {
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

/**
 * Send the request; on an admin 403 or API-key 401, prompt and retry. Each kind
 * of sign-in is asked for at most once (a key sign-in can be followed by an
 * admin one). Throws ApiError unless ok.
 */
async function sendOk(path: string, options: Omit<RequestOptions<unknown>, 'schema'>): Promise<Response> {
  const asked = new Set<SignInKind>();
  for (;;) {
    const response = await send(path, options);
    if (response.ok) {
      const backup = response.headers.get('X-AARVI-Backup');
      if (backup === 'pending' || backup === 'partial') onBackupWarning?.(backup);
      return response;
    }

    const error = await toApiError(response);
    const kind = error.signInKind;
    if (!kind || asked.has(kind) || options.promptForAdmin === false || !adminPrompt) throw error;
    asked.add(kind);
    if (!(await adminPrompt(kind))) throw error;
  }
}

/** Call the API and validate the JSON response. Throws ApiError on failure. */
export async function apiRequest<T>(path: string, options: RequestOptions<T>): Promise<T> {
  const response = await sendOk(path, options);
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

export interface Download {
  blob: Blob;
  filename: string;
}

function decodedFilename(disposition: string): string | undefined {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  if (encoded) {
    try {
      return decodeURIComponent(encoded);
    } catch {
      /* fall through to the plain filename */
    }
  }
  return /filename="?([^";]+)"?/i.exec(disposition)?.[1];
}

function filenameFrom(disposition: string | null, fallback: string): string {
  const name = (disposition ? decodedFilename(disposition) : undefined) ?? fallback;
  // Never let a server-supplied name carry a path.
  return name.replace(/[\\/]/g, '_');
}

/**
 * Download a file (backup ZIP, CSV) through the same error and admin-sign-in
 * handling as apiRequest, so a protected export asks for the passcode first.
 */
export async function apiDownload(
  path: string,
  { fallbackName, signal }: { fallbackName: string; signal?: AbortSignal },
): Promise<Download> {
  const response = await sendOk(path, signal ? { signal } : {});
  const blob = await response.blob();
  return { blob, filename: filenameFrom(response.headers.get('Content-Disposition'), fallbackName) };
}

/** Hand a downloaded blob to the browser as a file save. */
export function saveDownload({ blob, filename }: Download): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  link.rel = 'noopener';
  document.body.append(link);
  link.click();
  link.remove();
  // Give the browser a moment to start the download before releasing the URL.
  window.setTimeout(() => {
    URL.revokeObjectURL(url);
  }, 1000);
}
