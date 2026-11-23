import { apiRequest } from './client';
import { authStatusSchema, healthSchema, loginResponseSchema, okMessageSchema } from './schemas';

/** Endpoint functions for the API routes the shell needs. Feature phases add their own. */
export const api = {
  health: (signal?: AbortSignal) =>
    apiRequest('/api/health', { schema: healthSchema, ...(signal && { signal }) }),

  authStatus: (signal?: AbortSignal) =>
    apiRequest('/api/auth/status', { schema: authStatusSchema, ...(signal && { signal }) }),

  login: (passcode: string) =>
    apiRequest('/api/auth/login', {
      method: 'POST',
      body: { passcode },
      schema: loginResponseSchema,
      promptForAdmin: false,
    }),

  /** Sign this browser in with the API key; the session cookie carries it afterwards. */
  apiKeyLogin: (apiKey: string) =>
    apiRequest('/api/auth/key', {
      method: 'POST',
      body: { api_key: apiKey },
      schema: okMessageSchema,
      promptForAdmin: false,
    }),

  logout: () =>
    apiRequest('/api/auth/logout', { method: 'POST', schema: okMessageSchema, promptForAdmin: false }),
};

export const queryKeys = {
  health: ['health'] as const,
  authStatus: ['auth', 'status'] as const,
};
