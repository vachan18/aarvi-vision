import type { Pose } from '@/services/api/people';

export interface PoseSlot {
  index: number;
  pose: Pose;
  label: string;
  short: string;
  /** Spoken by the camera studio (register.js POSE_AUDIO_GUIDANCE). */
  guidance: string;
}

/** The four guided angles of the classic page (register.js SLOTS); frontal comes first. */
export const POSE_SLOTS: readonly PoseSlot[] = [
  {
    index: 0,
    pose: 'frontal',
    label: 'Frontal',
    short: 'Look straight ahead',
    guidance: 'Center face in frame. Look straight ahead.',
  },
  {
    index: 1,
    pose: 'left',
    label: 'Slight left',
    short: 'Turn head about 15° left',
    guidance: 'Turn head slightly left, approximately 15 degrees.',
  },
  {
    index: 2,
    pose: 'right',
    label: 'Slight right',
    short: 'Turn head about 15° right',
    guidance: 'Turn head slightly right, approximately 15 degrees.',
  },
  {
    index: 3,
    pose: 'smile',
    label: 'Smile',
    short: 'Natural smile',
    guidance: 'Smile naturally for expression capture.',
  },
];

/** The slot at a position (0-3). */
export function poseSlot(index: number): PoseSlot {
  const slot = POSE_SLOTS[index];
  if (!slot) throw new RangeError(`No pose slot ${index}`);
  return slot;
}

export const slotInputId = (index: number) => `photo-slot-${index}`;
