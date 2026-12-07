import { z } from 'zod';

import { apiRequest } from './client';

/** One detected face from POST /api/recognize (app/services/recognition_service.py). */
export const faceSchema = z.object({
  box: z.object({ x: z.number(), y: z.number(), width: z.number(), height: z.number() }),
  detection_confidence: z.number().optional(),
  status: z.enum(['recognized', 'uncertain', 'unknown']),
  person_id: z.number().int().nullable(),
  name: z.string().nullable(),
  similarity: z.number(),
  expression: z
    .object({
      /** "classified", "uncertain" or "unusable" (crop too small or blurred). */
      status: z.string(),
      label: z.string().nullish(),
      candidate: z.string().nullish(),
      confidence: z.number().nullish(),
      scores: z.record(z.string(), z.number()).nullish(),
    })
    .nullish(),
  multi_photo: z.boolean().optional(),
  photos_count: z.number().optional(),
});
export type Face = z.infer<typeof faceSchema>;

const recognitionOkSchema = z.object({
  status: z.literal('ok'),
  faces_count: z.number().int(),
  faces: z.array(faceSchema),
  processing_time_ms: z.number(),
  detection_time_ms: z.number().optional(),
  recognition_time_ms: z.number().optional(),
});
export type RecognitionResult = z.infer<typeof recognitionOkSchema>;

/** The server sheds load by dropping a frame when a newer one from the same client arrives. */
const recognitionDroppedSchema = z.object({ status: z.literal('dropped'), message: z.string().optional() });

export const recognitionResponseSchema = z.discriminatedUnion('status', [
  recognitionOkSchema,
  recognitionDroppedSchema,
]);
export type RecognitionResponse = z.infer<typeof recognitionResponseSchema>;

export const suggestionSchema = z.object({
  cluster_id: z.string(),
  sightings_count: z.number().int(),
  first_seen: z.string().nullish(),
  last_seen: z.string().nullish(),
  /** A data: URL of the face crop, or null. Shown locally only. */
  thumbnail: z.string().nullish(),
});
export type Suggestion = z.infer<typeof suggestionSchema>;

const suggestionsResponseSchema = z.object({
  status: z.literal('ok'),
  suggestions: z.array(suggestionSchema),
});

const enrollResponseSchema = z.object({
  status: z.literal('ok'),
  message: z.string(),
  person: z.object({ id: z.number().int(), name: z.string() }),
});

const okSchema = z.object({ status: z.literal('ok') });

export const recognitionApi = {
  /** Send one frame (JPEG data URL). Never more than one in flight: see useRecognitionLoop. */
  recognize: (image: string, signal?: AbortSignal) =>
    apiRequest('/api/recognize', {
      method: 'POST',
      body: { image },
      schema: recognitionResponseSchema,
      ...(signal && { signal }),
    }),

  suggestions: (signal?: AbortSignal) =>
    // Admin only (#116). Polled in the background, so never open the passcode dialog.
    apiRequest('/api/suggestions/unknown', {
      schema: suggestionsResponseSchema,
      promptForAdmin: false,
      ...(signal && { signal }),
    }),

  /** The server refuses enrolment unless the person's consent is confirmed (#162). */
  enrollSuggestion: (clusterId: string, name: string, consent: boolean) =>
    apiRequest(`/api/suggestions/unknown/${encodeURIComponent(clusterId)}/enroll`, {
      method: 'POST',
      body: { name, consent },
      schema: enrollResponseSchema,
    }),

  dismissSuggestion: (clusterId: string) =>
    apiRequest(`/api/suggestions/unknown/${encodeURIComponent(clusterId)}/dismiss`, {
      method: 'POST',
      schema: okSchema,
    }),
};
