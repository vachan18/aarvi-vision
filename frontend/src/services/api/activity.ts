import { z } from 'zod';

import { apiDownload, apiRequest } from './client';
import { historyPageSchema, okMessageSchema } from './schemas';

/**
 * History, insights and system endpoints (app/routes/api.py), used by Home, Activity and Settings
 * (#191, #193). No new routes: the existing contract is used as is.
 */

const withSignal = (signal?: AbortSignal) => (signal ? { signal } : {});

export const historyStatsSchema = z.object({
  status: z.literal('ok'),
  stats: z.object({
    total_logs: z.number().int(),
    recognized_count: z.number().int(),
    unknown_count: z.number().int(),
    today_count: z.number().int(),
    unique_persons: z.number().int(),
    top_expression: z.string(),
  }),
});
export type HistoryStats = z.infer<typeof historyStatsSchema>['stats'];

export const presenceSchema = z.object({
  status: z.literal('ok'),
  total_persons: z.number().int(),
  present_today_count: z.number().int(),
  persons: z.array(
    z.object({
      person_id: z.number().int(),
      name: z.string(),
      is_guest: z.boolean(),
      last_seen: z.string().nullable(),
      appearances_today: z.number().int(),
      total_appearances: z.number().int(),
      is_present_today: z.boolean(),
      hourly_frequency_today: z.array(z.number()).default([]),
    }),
  ),
});
export type Presence = z.infer<typeof presenceSchema>;

export const metricsSchema = z.object({
  status: z.literal('ok'),
  today: z.object({
    total_recognitions: z.number(),
    unique_people: z.number(),
    avg_confidence_pct: z.number().optional(),
    peak_hour: z.string().nullable().optional(),
    peak_hour_count: z.number().optional(),
  }),
  yesterday: z.object({ total_recognitions: z.number(), unique_people: z.number() }),
  all_time: z.object({ total_recognitions: z.number() }),
});
export type Metrics = z.infer<typeof metricsSchema>;

export const expressionsSchema = z.object({
  status: z.literal('ok'),
  range: z.string(),
  total_count: z.number(),
  distribution: z.array(
    z.object({ label: z.string(), raw_label: z.string(), count: z.number(), percentage: z.number() }),
  ),
});
export type Expressions = z.infer<typeof expressionsSchema>;

export const latencySchema = z.object({
  status: z.literal('ok'),
  samples_count: z.number(),
  avg_total_ms: z.number(),
  avg_detection_ms: z.number(),
  avg_recognition_ms: z.number(),
  current_fps: z.number(),
  spikes_count: z.number(),
});
export type Latency = z.infer<typeof latencySchema>;

const modelSchema = z.object({ name: z.string(), type: z.string().optional(), loaded: z.boolean() });

export const diagnosticsSchema = z.object({
  status: z.literal('ok'),
  environment: z.object({ python: z.string(), opencv: z.string(), os: z.string() }).partial(),
  models: z.object({
    face_detector: modelSchema,
    face_recognizer: modelSchema.extend({
      needs_reindexing: z.boolean().optional(),
      legacy_embeddings_count: z.number().optional(),
    }),
    expression_classifier: modelSchema,
  }),
  database: z.object({
    size_bytes: z.number(),
    persons_count: z.number(),
    images_count: z.number(),
    embeddings_count: z.number(),
    logs_count: z.number(),
    upload_assets: z.object({ file_count: z.number(), size_bytes: z.number() }).optional(),
  }),
  request_queue: z
    .object({
      avg_processing_latency_ms: z.number(),
      dropped_frames: z.number(),
      processed_frames: z.number(),
    })
    .partial()
    .optional(),
  retention: z
    .object({
      scheduler_enabled: z.boolean(),
      interval_seconds: z.number(),
      history_retention_days: z.number(),
      last_purge_at: z.string().nullable(),
      expired_pending_count: z.number(),
    })
    .partial()
    .optional(),
});
export type Diagnostics = z.infer<typeof diagnosticsSchema>;

export const migrationsSchema = z.object({
  status: z.literal('ok'),
  current_version: z.number(),
  migrations: z.array(z.object({ version: z.number(), name: z.string(), applied_at: z.string().nullable() })),
});

export const benchmarkSchema = z.object({
  status: z.literal('ok'),
  iterations: z.number(),
  fps: z.number(),
  total_latency: z.object({ avg_ms: z.number(), min_ms: z.number(), max_ms: z.number() }),
  recommendations: z.array(z.string()).default([]),
});
export type Benchmark = z.infer<typeof benchmarkSchema>;

export const purgeSchema = z.object({
  status: z.literal('ok'),
  result: z.record(z.string(), z.unknown()),
});

const countMessageSchema = okMessageSchema.extend({ count: z.number().optional() });

export interface HistoryFilters {
  q?: string;
  personId?: number;
  /** Inclusive lower bound, an ISO timestamp in UTC like the stored ones. */
  start?: string;
  /** Inclusive upper bound, an ISO timestamp in UTC. */
  end?: string;
  expression?: string;
  limit?: number;
  offset?: number;
}

export function historyQuery(filters: HistoryFilters): string {
  const params = new URLSearchParams();
  if (filters.q?.trim()) params.set('q', filters.q.trim());
  if (filters.personId !== undefined) params.set('person_id', String(filters.personId));
  if (filters.start) params.set('start_date', filters.start);
  if (filters.end) params.set('end_date', filters.end);
  if (filters.expression) params.set('expression', filters.expression);
  if (filters.limit !== undefined) params.set('limit', String(filters.limit));
  if (filters.offset !== undefined) params.set('offset', String(filters.offset));
  return params.toString();
}

/** Stored timestamps are "YYYY-MM-DDTHH:MM:SS+00:00"; bounds use the same shape so they compare as text. */
export function toStoredTimestamp(date: Date): string {
  return `${date.toISOString().slice(0, 19)}+00:00`;
}

/** Midnight today, in the user's time zone, as a stored timestamp. */
export function startOfToday(now = new Date()): string {
  return toStoredTimestamp(new Date(now.getFullYear(), now.getMonth(), now.getDate()));
}

export function daysAgo(days: number, now = new Date()): string {
  return toStoredTimestamp(new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + 1));
}

export const activityApi = {
  history: (filters: HistoryFilters, signal?: AbortSignal) =>
    apiRequest(`/api/history?${historyQuery(filters)}`, { schema: historyPageSchema, ...withSignal(signal) }),

  stats: (signal?: AbortSignal) =>
    apiRequest('/api/history/stats', { schema: historyStatsSchema, ...withSignal(signal) }),

  removeLog: (id: number) => apiRequest(`/api/history/${id}`, { method: 'DELETE', schema: okMessageSchema }),

  clearHistory: () => apiRequest('/api/history', { method: 'DELETE', schema: countMessageSchema }),

  exportHistory: (filters: HistoryFilters) =>
    apiDownload(`/api/history/export?${historyQuery({ ...filters, limit: undefined, offset: undefined })}`, {
      fallbackName: 'recognition-history.csv',
    }),

  presence: (signal?: AbortSignal) =>
    apiRequest('/api/analytics/presence', { schema: presenceSchema, ...withSignal(signal) }),

  exportPresence: () => apiDownload('/api/analytics/presence/export', { fallbackName: 'presence.csv' }),

  metrics: (signal?: AbortSignal) =>
    apiRequest('/api/analytics/metrics', { schema: metricsSchema, ...withSignal(signal) }),

  expressions: (range: '24h' | '7d' | '30d', signal?: AbortSignal) =>
    apiRequest(`/api/analytics/expressions?range=${range}`, {
      schema: expressionsSchema,
      ...withSignal(signal),
    }),

  latency: (signal?: AbortSignal) =>
    apiRequest('/api/analytics/latency', { schema: latencySchema, ...withSignal(signal) }),
};

export const systemApi = {
  diagnostics: (signal?: AbortSignal) =>
    apiRequest('/api/diagnostics', { schema: diagnosticsSchema, ...withSignal(signal) }),

  migrations: (signal?: AbortSignal) =>
    apiRequest('/api/database/migrations', { schema: migrationsSchema, ...withSignal(signal) }),

  benchmark: () => apiRequest('/api/benchmark', { method: 'POST', body: {}, schema: benchmarkSchema }),

  reindex: () =>
    apiRequest('/api/diagnostics/reindex-embeddings', {
      method: 'POST',
      body: {},
      schema: okMessageSchema.partial(),
    }),

  recompute: () =>
    apiRequest('/api/diagnostics/recompute', { method: 'POST', body: {}, schema: okMessageSchema.partial() }),

  clearCache: () =>
    apiRequest('/api/diagnostics/clear-cache', {
      method: 'POST',
      body: {},
      schema: okMessageSchema.partial(),
    }),

  purgeExpired: () => apiRequest('/api/retention/purge', { method: 'POST', body: {}, schema: purgeSchema }),
};

export const activityKeys = {
  all: ['activity'] as const,
  history: (filters: HistoryFilters) => ['activity', 'history', filters] as const,
  stats: ['activity', 'stats'] as const,
  presence: ['activity', 'presence'] as const,
  metrics: ['activity', 'metrics'] as const,
  expressions: (range: string) => ['activity', 'expressions', range] as const,
  latency: ['activity', 'latency'] as const,
  week: ['activity', 'week'] as const,
};

export const systemKeys = {
  diagnostics: ['system', 'diagnostics'] as const,
  migrations: ['system', 'migrations'] as const,
};
