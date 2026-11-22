import { z } from 'zod';

// Zod 4 speeds up parsing by compiling code with `new Function`. The CSP forbids eval,
// so the probe alone raises a violation report: use the interpreter instead.
z.config({ jitless: true });

/** Error envelope used by every /api route: {"status": "error", "error": {"code", "message"}}. */
export const errorEnvelopeSchema = z.object({
  status: z.literal('error'),
  error: z.object({
    code: z.number().int(),
    message: z.string(),
    /** Set on cross-site rejections ([H10] #146); a passcode cannot fix those. */
    reason: z.string().optional(),
  }),
});
export type ErrorEnvelope = z.infer<typeof errorEnvelopeSchema>;

export const healthSchema = z.object({
  status: z.literal('ok'),
  product: z.string(),
  brand_descriptor: z.string(),
  tagline: z.string(),
  version: z.string(),
  timestamp: z.string(),
  capabilities: z.record(z.string(), z.boolean()),
});
export type Health = z.infer<typeof healthSchema>;

export const authStatusSchema = z.object({
  status: z.literal('ok'),
  admin_protection_enabled: z.boolean(),
  is_admin: z.boolean(),
});
export type AuthStatus = z.infer<typeof authStatusSchema>;

/** The login response also carries a token; the browser relies on the HttpOnly cookie and never keeps it. */
export const loginResponseSchema = z.object({ status: z.literal('ok'), message: z.string() });

export const okMessageSchema = z.object({ status: z.literal('ok'), message: z.string() });
