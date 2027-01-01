import { useId } from 'react';

import { Switch } from '@/components/ui/switch';

import type { FaceBlinks } from '../useEyeBlink';

interface BlinkPanelProps {
  enabled: boolean;
  onToggle: (on: boolean) => void;
  count: number;
  faces: FaceBlinks[];
  status: string;
}

/** Optional blink counter. It runs in this browser and never decides who is live. */
export function BlinkPanel({ enabled, onToggle, count, faces, status }: BlinkPanelProps) {
  const facesHeadingId = useId();
  return (
    <div className="flex flex-col gap-2 px-1 py-1">
      <Switch
        label={<strong>Count eye blinks</strong>}
        description="Optional. Runs on this device. Blink counts stay in memory and are not saved."
        checked={enabled}
        onChange={(event) => {
          onToggle(event.target.checked);
        }}
      />
      {enabled && (
        <p className="text-base text-text">
          <strong className="tabular">{count}</strong> {count === 1 ? 'blink' : 'blinks'} this camera session
        </p>
      )}
      {faces.length > 1 && (
        <div>
          <h3 id={facesHeadingId} className="mb-2 text-sm font-semibold text-text-3">
            Blinks per face, left to right
          </h3>
          <ul aria-labelledby={facesHeadingId} className="flex flex-col gap-2 text-sm text-text">
            {faces.map((face, index) => (
              <li key={face.trackId}>
                <span className="text-text-2">Face {index + 1}:</span>{' '}
                <strong className="tabular">{face.count}</strong> {face.count === 1 ? 'blink' : 'blinks'}
              </li>
            ))}
          </ul>
        </div>
      )}
      <p className="text-sm text-text-2" role="status" aria-live="polite">
        {status}
      </p>
    </div>
  );
}
