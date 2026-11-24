import { apiDownload, apiRequest } from './client';
import {
  batchSummarySchema,
  consentResponseSchema,
  historyPageSchema,
  importResultSchema,
  okMessageSchema,
  personListSchema,
  personResponseSchema,
} from './schemas';

/** Pose names stored with each photo (register.js SLOTS). */
export type Pose = 'frontal' | 'left' | 'right' | 'smile';

export interface NewPerson {
  name: string;
  isGuest: boolean;
  /** Only sent for guests. */
  expiresInDays?: number;
  /** Filled pose slots in slot order; the first must be the frontal photo. */
  photos: { pose: Pose; file: Blob; filename: string }[];
}

const withSignal = (signal?: AbortSignal) => (signal ? { signal } : {});

/** People endpoints (app/routes/api.py). No new routes: the existing contract is used as is (#138). */
export const peopleApi = {
  list: (query = '', signal?: AbortSignal) => {
    const q = query.trim();
    return apiRequest(q ? `/api/persons?q=${encodeURIComponent(q)}` : '/api/persons', {
      schema: personListSchema,
      ...withSignal(signal),
    });
  },

  get: (id: number, signal?: AbortSignal) =>
    apiRequest(`/api/persons/${id}`, { schema: personResponseSchema, ...withSignal(signal) }),

  activity: (id: number, signal?: AbortSignal) =>
    apiRequest(`/api/history?person_id=${id}&limit=50`, {
      schema: historyPageSchema,
      ...withSignal(signal),
    }),

  consent: (id: number, signal?: AbortSignal) =>
    apiRequest(`/api/persons/${id}/consent`, { schema: consentResponseSchema, ...withSignal(signal) }),

  /** Same multipart shape as the classic register.js: images plus pose_<n> by photo position. */
  create: (person: NewPerson) => {
    const form = new FormData();
    form.append('name', person.name);
    form.append('consent', 'true');
    if (person.isGuest) {
      form.append('is_guest', 'true');
      if (person.expiresInDays !== undefined) form.append('expires_in_days', String(person.expiresInDays));
    }
    person.photos.forEach((photo, index) => {
      form.append('images', photo.file, photo.filename);
      form.append(`pose_${index}`, photo.pose);
    });
    return apiRequest('/api/persons', { method: 'POST', body: form, schema: personResponseSchema });
  },

  rename: (id: number, name: string) =>
    apiRequest(`/api/persons/${id}`, { method: 'PUT', body: { name }, schema: personResponseSchema }),

  replacePhoto: (id: number, file: File) => {
    const form = new FormData();
    form.append('image', file);
    return apiRequest(`/api/persons/${id}/image`, {
      method: 'POST',
      body: form,
      schema: personResponseSchema,
    });
  },

  remove: (id: number) => apiRequest(`/api/persons/${id}`, { method: 'DELETE', schema: okMessageSchema }),

  removePhoto: (id: number, imageId: number) =>
    apiRequest(`/api/persons/${id}/images/${imageId}`, { method: 'DELETE', schema: okMessageSchema }),

  exportBackup: () => apiDownload('/api/database/export', { fallbackName: 'aarvi-backup.zip' }),

  restoreBackup: (file: File) => {
    const form = new FormData();
    form.append('backup', file);
    form.append('mode', 'restore');
    return apiRequest('/api/database/import', { method: 'POST', body: form, schema: importResultSchema });
  },

  /** The caller must have confirmed that everyone in the archive consented (#116). */
  batchRegister: (file: File, requireFace: boolean) => {
    const form = new FormData();
    form.append('batch', file);
    form.append('require_face', requireFace ? 'true' : 'false');
    form.append('consent', 'true');
    return apiRequest('/api/people/batch', { method: 'POST', body: form, schema: batchSummarySchema });
  },
};

export const peopleKeys = {
  all: ['people'] as const,
  list: (query: string) => ['people', 'list', query.trim()] as const,
  detail: (id: number) => ['people', 'detail', id] as const,
  activity: (id: number) => ['people', 'activity', id] as const,
  consent: (id: number) => ['people', 'consent', id] as const,
  /** Exact-name lookups for the duplicate warning; not invalidated by every change. */
  duplicate: (name: string) => ['people', 'duplicate', name.trim().toLowerCase()] as const,
};
