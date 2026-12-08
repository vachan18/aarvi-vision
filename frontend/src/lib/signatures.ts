import { useSyncExternalStore } from 'react';

import { readStorage, writeStorage } from './preferences';

/**
 * Signature colours (Signature design, #190): each known person gets a colour that appears as the
 * ring round their face, a band on their card and the tint behind their name in Who's here.
 * Stored in this browser only (an owner decision): nothing is sent to the server, and a person
 * without a saved choice gets a stable colour from their id.
 */
export const SIGNATURES = ['rose', 'mint', 'sky', 'apricot', 'lilac', 'aqua', 'lemon', 'sand'] as const;
export type Signature = (typeof SIGNATURES)[number];

export const SIGNATURE_LABELS: Record<Signature, string> = {
  rose: 'Rose',
  mint: 'Mint',
  sky: 'Sky',
  apricot: 'Apricot',
  lilac: 'Lilac',
  aqua: 'Aqua',
  lemon: 'Lemon',
  sand: 'Sand',
};

export const SIGNATURE_STORAGE_KEY = 'aarvi_signatures';
const CHANGE_EVENT = 'aarvi:signatures';

function isSignature(value: unknown): value is Signature {
  return typeof value === 'string' && (SIGNATURES as readonly string[]).includes(value);
}

/** Saved choices, keyed by person id. Anything malformed in storage is ignored, never applied. */
export function loadSignatures(): Record<number, Signature> {
  const raw = readStorage(SIGNATURE_STORAGE_KEY);
  if (!raw) return {};
  try {
    const parsed: unknown = JSON.parse(raw);
    if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) return {};
    const result: Record<number, Signature> = {};
    for (const [key, value] of Object.entries(parsed)) {
      const id = Number(key);
      if (Number.isSafeInteger(id) && id > 0 && isSignature(value)) result[id] = value;
    }
    return result;
  } catch {
    return {};
  }
}

/** The default colour for a person: stable for their id, and different for consecutive ids. */
export function defaultSignature(personId: number): Signature {
  const index = Number.isSafeInteger(personId) && personId > 0 ? (personId - 1) % SIGNATURES.length : 0;
  return SIGNATURES[index] ?? 'rose';
}

export function signatureFor(
  personId: number,
  saved: Record<number, Signature> = loadSignatures(),
): Signature {
  return saved[personId] ?? defaultSignature(personId);
}

export function saveSignature(personId: number, signature: Signature): void {
  if (!Number.isSafeInteger(personId) || personId <= 0 || !isSignature(signature)) return;
  writeStorage(SIGNATURE_STORAGE_KEY, JSON.stringify({ ...loadSignatures(), [personId]: signature }));
  window.dispatchEvent(new Event(CHANGE_EVENT));
}

/** The CSS custom property holding a signature's colour for the current theme and intensity. */
export function signatureColor(signature: Signature | 'unsure'): string {
  return `var(--sig-${signature})`;
}

function subscribe(onChange: () => void): () => void {
  const onStorage = (event: StorageEvent) => {
    if (event.key === null || event.key === SIGNATURE_STORAGE_KEY) onChange();
  };
  window.addEventListener('storage', onStorage);
  window.addEventListener(CHANGE_EVENT, onChange);
  return () => {
    window.removeEventListener('storage', onStorage);
    window.removeEventListener(CHANGE_EVENT, onChange);
  };
}

/** A person's signature, updated when it changes here or in another tab. */
export function useSignature(personId: number): Signature {
  return useSyncExternalStore(
    subscribe,
    () => signatureFor(personId),
    () => defaultSignature(personId),
  );
}
