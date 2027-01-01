import { useCallback, useRef, useState } from 'react';

import { readAsDataUrl } from '../shared/dataUrl';
import { preparePhoto } from '../shared/preparePhoto';
import { POSE_SLOTS } from './poses';

export interface SlotPhoto {
  blob: Blob;
  filename: string;
  /** A data: URL (the CSP blocks blob: images). */
  previewUrl: string;
  source: 'upload' | 'camera';
}

export type Slots = readonly (SlotPhoto | null)[];

const EMPTY: Slots = POSE_SLOTS.map(() => null);

/** Increase a slot's version, so a slower read for an older choice is ignored. */
function bump(versions: number[], index: number): number {
  const next = (versions[index] ?? 0) + 1;
  versions[index] = next;
  return next;
}

/** The four pose slots. A newer choice for a slot always wins over a slower earlier one. */
export function usePhotoSlots() {
  const [slots, setSlots] = useState<Slots>(EMPTY);
  const versions = useRef<number[]>([]);

  const setSlot = useCallback((index: number, value: SlotPhoto | null) => {
    setSlots((list) => list.map((slot, i) => (i === index ? value : slot)));
  }, []);

  /** Resolves false if the photo could not be read. */
  const setPhoto = useCallback(
    async (index: number, blob: Blob, filename: string, source: SlotPhoto['source']): Promise<boolean> => {
      const version = bump(versions.current, index);
      try {
        const photo = await preparePhoto(blob, filename);
        const previewUrl = await readAsDataUrl(photo.blob);
        if (versions.current[index] === version) setSlot(index, { ...photo, previewUrl, source });
        return true;
      } catch {
        return false;
      }
    },
    [setSlot],
  );

  const clear = useCallback(
    (index: number) => {
      bump(versions.current, index);
      setSlot(index, null);
    },
    [setSlot],
  );

  const clearAll = useCallback(() => {
    POSE_SLOTS.forEach((slot) => bump(versions.current, slot.index));
    setSlots(EMPTY);
  }, []);

  return { slots, setPhoto, clear, clearAll };
}

export const filledCount = (slots: Slots) => slots.filter(Boolean).length;
