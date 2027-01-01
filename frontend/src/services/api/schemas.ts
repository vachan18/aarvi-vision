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
  /** API_KEY is set: the browser must sign in with the key once ([H6] #80). */
  api_key_required: z.boolean().default(false),
  /** This browser holds a key (or admin) session, or no key is required. */
  api_authenticated: z.boolean().default(true),
  /** An encrypted copy is kept with an outside provider: privacy text must say so. */
  offsite_copy: z.boolean().default(false),
});
export type AuthStatus = z.infer<typeof authStatusSchema>;

/** Sign-in responses carry no token: the session is the HttpOnly cookie ([H6] #80). */
export const loginResponseSchema = z.object({ status: z.literal('ok'), message: z.string() });

export const okMessageSchema = z.object({ status: z.literal('ok'), message: z.string() });

// ---- People ([O3] #142) ---------------------------------------------------------

/** A row of GET /api/persons (app/services/person_service.py list_persons). */
export const personSummarySchema = z.object({
  id: z.number().int(),
  name: z.string(),
  is_guest: z.boolean(),
  expires_at: z.string().nullable(),
  consent_given_at: z.string().nullable(),
  consent_version: z.string().nullable(),
  created_at: z.string().nullable(),
  updated_at: z.string().nullable(),
  has_image: z.boolean(),
  image_url: z.string().nullable(),
  images_count: z.number().int(),
  has_embedding: z.boolean(),
  embeddings_count: z.number().int(),
});
export type PersonSummary = z.infer<typeof personSummarySchema>;

export const personListSchema = z.object({
  status: z.literal('ok'),
  count: z.number().int(),
  persons: z.array(personSummarySchema),
});

export const personImageSchema = z.object({
  id: z.number().int(),
  url: z.string(),
  created_at: z.string().nullable(),
  pose: z.string().nullable(),
  is_primary: z.boolean(),
});
export type PersonImage = z.infer<typeof personImageSchema>;

/** GET /api/persons/:id (get_person): the summary plus its photos. */
export const personSchema = personSummarySchema.extend({
  images: z.array(personImageSchema),
});
export type Person = z.infer<typeof personSchema>;

export const personResponseSchema = z.object({
  status: z.literal('ok'),
  message: z.string().optional(),
  person: personSchema,
});

export const historyLogSchema = z.object({
  id: z.number().int(),
  person_id: z.number().int().nullable(),
  person_name: z.string(),
  timestamp: z.string(),
  confidence: z.number().nullable(),
  expression: z.string().nullable(),
  // Encrypted at rest; fetched from GET /api/history/<id>/thumbnail ([H7] #81).
  thumbnail_url: z.string().nullable(),
  status: z.string(),
});
export type HistoryLog = z.infer<typeof historyLogSchema>;

export const historyPageSchema = z.object({
  status: z.literal('ok'),
  total: z.number().int(),
  logs: z.array(historyLogSchema),
});
export type HistoryPage = z.infer<typeof historyPageSchema>;

export const consentCertificateSchema = z.object({
  certificate_id: z.string(),
  person_id: z.number().int(),
  person_name: z.string(),
  consent_status: z.string(),
  consent_version: z.string().nullable(),
  consent_timestamp_utc: z.string().nullable(),
  policy_text: z.string(),
  policy_sha256_hash: z.string().nullable(),
  pseudonymized_client_hash: z.string().nullable(),
  storage_guarantee: z.string(),
  verified: z.boolean(),
});
export type ConsentCertificate = z.infer<typeof consentCertificateSchema>;

export const consentResponseSchema = z.object({
  status: z.literal('ok'),
  consent: consentCertificateSchema,
});

/** POST /api/database/import (backup_service.py import_backup). */
export const importResultSchema = z.object({
  status: z.literal('ok'),
  message: z.string(),
  persons_restored: z.number().int(),
  images_restored: z.number().int(),
});
export type ImportResult = z.infer<typeof importResultSchema>;

/** POST /api/people/batch (batch_enrollment_service.py process_batch_zip). */
export const batchSummarySchema = z.object({
  status: z.literal('success'),
  summary: z.object({
    total_files: z.number().int(),
    persons_created: z.number().int(),
    persons_updated: z.number().int(),
    images_enrolled: z.number().int(),
    skipped_files: z.number().int(),
  }),
  results: z.array(
    z.object({
      person: z.string(),
      person_id: z.number().int().nullable().optional(),
      action: z.string(),
      images_enrolled: z.number().int(),
      errors: z.array(z.string()),
    }),
  ),
  skipped: z.array(z.object({ filename: z.string(), reason: z.string() })),
});
export type BatchSummary = z.infer<typeof batchSummarySchema>;
