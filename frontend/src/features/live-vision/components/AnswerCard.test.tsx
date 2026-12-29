import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

import type { RecognitionResult } from '@/services/api/recognition';

import { AnswerCard } from './AnswerCard';

function renderAnswer(
  result: RecognitionResult | null,
  livenessStatus: 'checking' | 'rejected' | null = null,
) {
  return render(
    <AnswerCard
      result={result}
      cameraOn={false}
      scanning={false}
      livenessStatus={livenessStatus}
      imageFor={() => null}
      onRepeat={vi.fn()}
    />,
  );
}

describe('AnswerCard liveness feedback', () => {
  it.each([
    ['required', 'Live check needed'],
    ['rejected', 'Live check not confirmed'],
  ] as const)('explains a %s liveness result without claiming no face is present', (status, title) => {
    renderAnswer({
      status: 'ok',
      faces_count: 0,
      faces: [],
      processing_time_ms: 3,
      liveness: { status },
    });

    const answer = screen.getByRole('region', { name: 'Answer' });
    expect(answer).toHaveTextContent(title);
    expect(answer).not.toHaveTextContent('Nobody in view');
    expect(answer).not.toHaveTextContent('No face is in front of the camera');
  });

  it.each([
    ['checking', 'Checking live response…'],
    ['rejected', 'Live check not confirmed'],
  ] as const)('shows %s when liveness has no recognition response', (status, title) => {
    renderAnswer(null, status);

    expect(screen.getByRole('region', { name: 'Answer' })).toHaveTextContent(title);
    expect(screen.getByRole('region', { name: 'Answer' })).not.toHaveTextContent('Nobody in view');
  });
});
