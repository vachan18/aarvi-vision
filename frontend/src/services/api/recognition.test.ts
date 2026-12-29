import { describe, expect, it } from 'vitest';

import { recognitionResponseSchema } from './recognition';

const baseFace = {
  box: { x: 0, y: 0, width: 120, height: 120 },
  similarity: 0.62,
  expression: null,
};

function parseFace(raw: Record<string, unknown>) {
  const parsed = recognitionResponseSchema.parse({
    status: 'ok',
    faces_count: 1,
    faces: [raw],
    processing_time_ms: 10,
  });
  const faces = parsed.status === 'ok' ? parsed.faces : [];
  const face = faces.at(0);
  if (face === undefined) throw new Error('expected one face');
  return face;
}

describe('faceSchema confirmation (#92)', () => {
  it('shows a confirmed name, even on a frame that matched nobody', () => {
    const face = parseFace({
      ...baseFace,
      status: 'unknown',
      person_id: null,
      name: 'Unknown',
      confirmation: {
        state: 'confirmed',
        person_id: 7,
        name: 'Alice',
        frames_agreeing: 2,
        frames_required: 2,
      },
    });
    expect(face).toMatchObject({ status: 'recognized', person_id: 7, name: 'Alice' });
  });

  it('hides a per-frame match until it is confirmed', () => {
    const face = parseFace({
      ...baseFace,
      status: 'recognized',
      person_id: 7,
      name: 'Alice',
      confirmation: { state: 'pending', person_id: null, name: null, frames_agreeing: 1, frames_required: 2 },
    });
    expect(face).toMatchObject({ status: 'confirming', person_id: null, name: null });
  });

  it('keeps unknown and uncertain faces as they are', () => {
    const none = { state: 'none', person_id: null, name: null, frames_agreeing: 0, frames_required: 2 };
    expect(
      parseFace({ ...baseFace, status: 'unknown', person_id: null, name: 'Unknown', confirmation: none })
        .status,
    ).toBe('unknown');
    expect(
      parseFace({ ...baseFace, status: 'uncertain', person_id: null, name: 'Uncertain', confirmation: none })
        .status,
    ).toBe('uncertain');
  });

  it('hides recognized identities when confirmation metadata is missing', () => {
    expect(parseFace({ ...baseFace, status: 'recognized', person_id: 3, name: 'Bob' })).toMatchObject({
      status: 'confirming',
      person_id: null,
      name: null,
    });
  });
});
