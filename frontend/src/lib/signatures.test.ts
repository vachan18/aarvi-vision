import { act, renderHook } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import {
  defaultSignature,
  loadSignatures,
  saveSignature,
  SIGNATURE_STORAGE_KEY,
  SIGNATURES,
  signatureColor,
  signatureFor,
  useSignature,
} from './signatures';

describe('signature colours', () => {
  it('gives each id a stable colour and neighbours different ones', () => {
    expect(defaultSignature(1)).toBe('rose');
    expect(defaultSignature(2)).toBe('mint');
    expect(defaultSignature(1 + SIGNATURES.length)).toBe('rose');
    expect(defaultSignature(-3)).toBe('rose');
  });

  it('saves a choice in this browser only and reads it back', () => {
    saveSignature(7, 'aqua');
    expect(signatureFor(7)).toBe('aqua');
    expect(JSON.parse(localStorage.getItem(SIGNATURE_STORAGE_KEY) ?? '{}')).toEqual({ 7: 'aqua' });
  });

  it('ignores malformed storage instead of applying it', () => {
    localStorage.setItem(SIGNATURE_STORAGE_KEY, '{"1":"neon","x":"rose","2":"mint","-4":"sky"}');
    expect(loadSignatures()).toEqual({ 2: 'mint' });
    localStorage.setItem(SIGNATURE_STORAGE_KEY, 'not json');
    expect(loadSignatures()).toEqual({});
    localStorage.setItem(SIGNATURE_STORAGE_KEY, '["rose"]');
    expect(loadSignatures()).toEqual({});
  });

  it('refuses invalid ids and colours', () => {
    saveSignature(0, 'rose');
    // @ts-expect-error: an unknown colour from untyped code
    saveSignature(3, 'neon');
    expect(loadSignatures()).toEqual({});
  });

  it('maps a signature to its theme-aware CSS variable', () => {
    expect(signatureColor('lemon')).toBe('var(--sig-lemon)');
    expect(signatureColor('unsure')).toBe('var(--sig-unsure)');
  });

  it('updates subscribers when a colour changes', () => {
    const { result } = renderHook(() => useSignature(4));
    expect(result.current).toBe('apricot');
    act(() => {
      saveSignature(4, 'lilac');
    });
    expect(result.current).toBe('lilac');
  });
});
