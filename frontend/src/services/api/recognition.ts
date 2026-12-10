import { z } from 'zod';

import { apiRequest } from './client';

/**
 * The stable identity of a face (#92). On a live stream a name is confirmed only after several
 * agreeing frames; a single image is confirmed from its one frame.
 */
const confirmationSchema = z.object({
  state: z.enum(['confirmed', 'pending', 'none']),
  person_id: z.number().int().nullable(),
  name: z.string().nullable(),
  frames_agreeing: z.number().int(),
  frames_required: z.number().int(),
});

/** One detected face as POST /api/recognize sends it (app/services/recognition_service.py). */
const rawFaceSchema = z.object({
  box: z.object({ x: z.number(), y: z.number(), width: z.number(), height: z.number() }),
  detection_confidence: z.number().optional(),
  /** This frame's decision only. The UI uses the confirmed one: see faceSchema. */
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
      /** The expression stable over recent frames, or null. Absent from older servers. */
      stable_label: z.string().nullish(),
    })
    .nullish(),
  multi_photo: z.boolean().optional(),
  photos_count: z.number().optional(),
  track_id: z.string().nullish(),
  confirmation: confirmationSchema.nullish(),
});

/**
 * A face as the UI shows it. "recognized" means the name is confirmed and safe to show and speak;
 * "confirming" means this frame matched someone but the name is not confirmed yet, so it is never
 * shown or spoken. A response without confirmation (older server) keeps its per-frame status.
 */
export const faceSchema = rawFaceSchema.transform((face) => {
  const confirmation = face.confirmation;
  if (!confirmation) return { ...face, status: face.status as FaceStatus };
  if (confirmation.state === 'confirmed') {
    return {
      ...face,
      status: 'recognized' as FaceStatus,
      person_id: confirmation.person_id,
      name: confirmation.name,
    };
  }
  if (face.status === 'recognized' || confirmation.state === 'pending') {
    return { ...face, status: 'confirming' as FaceStatus, person_id: null, name: null };
  }
  return { ...face, status: face.status as FaceStatus };
});
export type FaceStatus = 'recognized' | 'confirming' | 'uncertain' | 'unknown';
export type Face = z.output<typeof faceSchema>;

const recognitionOkSchema = z.object({
  status: z.literal('ok'),
  faces_count: z.number().int(),
  faces: z.array(faceSchema),
  /** The server's similarity cutoff for a match (RECOGNITION_COSINE_THRESHOLD). */
  match_threshold: z.number().optional(),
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
  /**
   * Send one frame (JPEG data URL). Never more than one in flight: see useRecognitionLoop.
   * Frames of one live session share a `streamId`, so the server confirms names over frames (#92).
   */
  recognize: (image: string, signal?: AbortSignal, streamId?: string) =>
    apiRequest('/api/recognize', {
      method: 'POST',
      body: streamId ? { image, stream_id: streamId } : { image },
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
