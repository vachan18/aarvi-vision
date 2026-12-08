import { ApertureIcon } from '@phosphor-icons/react';
import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { SelectField } from '@/components/ui/select-field';
import { useCamera } from '@/hooks/useCamera';
import { getVoiceService } from '@/services/voice/voiceService';

import { POSE_SLOTS, poseSlot } from './poses';

interface CameraStudioProps {
  /** The pose to capture first; null when the studio is closed. */
  startIndex: number | null;
  /** Which slots already have a photo, to find the next empty pose. */
  filled: readonly boolean[];
  onCapture: (index: number, photo: Blob) => void;
  onClose: () => void;
}

/** Guided webcam capture of the four poses (register.js camera studio). */
export function CameraStudio({ startIndex, filled, onCapture, onClose }: CameraStudioProps) {
  return (
    <Dialog
      open={startIndex !== null}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      {startIndex !== null && (
        <DialogContent
          title="Camera studio"
          description="Capture each pose with the camera. Press Space or select Capture."
          className="max-h-[calc(100dvh-2rem)] w-[min(44rem,calc(100vw-2rem))] overflow-y-auto"
        >
          <StudioBody startIndex={startIndex} filled={filled} onCapture={onCapture} onClose={onClose} />
        </DialogContent>
      )}
    </Dialog>
  );
}

function StudioBody({
  startIndex,
  filled,
  onCapture,
  onClose,
}: Omit<CameraStudioProps, 'startIndex'> & { startIndex: number }) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const captureRef = useRef<HTMLButtonElement>(null);
  const camera = useCamera(videoRef);
  const [active, setActive] = useState(startIndex);
  const [status, setStatus] = useState('');
  const [busy, setBusy] = useState(false);
  const slot = poseSlot(active);
  const { start } = camera;

  // The camera starts when the studio opens and stops when it closes (useCamera releases it on unmount).
  useEffect(() => {
    void start();
  }, [start]);

  useEffect(() => {
    if (camera.status === 'on') {
      getVoiceService().announce(slot.guidance, 'urgent');
      captureRef.current?.focus();
    }
  }, [camera.status, slot.guidance]);

  const captureLatest = useRef<() => void>(() => undefined);
  // Space captures anywhere in the studio (register.js); buttons and the camera list keep their own Space.
  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target instanceof Element ? event.target : null;
      if (event.key !== ' ' || target?.closest('button, select, input, a')) return;
      event.preventDefault();
      captureLatest.current();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
    };
  }, []);

  const capture = async () => {
    const video = videoRef.current;
    if (!video || camera.status !== 'on' || !video.videoWidth || busy) {
      setStatus('The camera is not ready yet. Wait a moment, then capture again.');
      return;
    }
    setBusy(true);
    try {
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      canvas.getContext('2d')?.drawImage(video, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise<Blob | null>((resolve) => {
        canvas.toBlob(resolve, 'image/jpeg', 0.88);
      });
      if (!blob) {
        setStatus('The photo could not be captured. Try again.');
        return;
      }
      onCapture(active, blob);

      const nowFilled = filled.map((value, index) => value || index === active);
      const captured = nowFilled.filter(Boolean).length;
      const next = POSE_SLOTS.find((candidate) => !nowFilled[candidate.index]);
      if (next) {
        const message = `Pose captured. ${captured} of 4 poses captured. Next: ${next.guidance}`;
        setStatus(message);
        getVoiceService().announce(message, 'urgent');
        setActive(next.index);
      } else {
        getVoiceService().announce('Pose captured. All 4 poses captured successfully.', 'urgent');
        onClose();
      }
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    captureLatest.current = () => void capture();
  });

  return (
    <div className="flex flex-col gap-4">
      <div className="rounded-md bg-accent-soft px-3 py-2">
        <p className="font-semibold text-accent-text">
          Pose {active + 1} of 4: {slot.label}
        </p>
        <p className="text-sm text-text">{slot.guidance}</p>
      </div>

      <div className="relative aspect-video overflow-hidden rounded-lg bg-sunken">
        <video
          ref={videoRef}
          muted
          playsInline
          aria-label={`Camera preview for the ${slot.label.toLowerCase()} pose`}
          className="size-full -scale-x-100 object-cover"
        />
        {camera.status !== 'on' && (
          <p className="absolute inset-0 flex items-center justify-center p-4 text-center text-text-2">
            {camera.status === 'starting'
              ? 'Starting the camera…'
              : camera.status === 'off'
                ? 'Camera is off'
                : ''}
          </p>
        )}
      </div>

      {camera.error && (
        <p role="alert" className="rounded-md bg-danger-soft px-3 py-2 text-sm text-danger">
          {camera.error}
        </p>
      )}
      <p role="status" className="min-h-5 text-sm text-text-2">
        {status}
      </p>

      {camera.devices.length > 1 && (
        <SelectField
          label="Camera"
          value={camera.deviceId}
          onChange={(event) => {
            camera.selectDevice(event.target.value);
          }}
          options={camera.devices.map((device) => ({ value: device.id, label: device.label }))}
        />
      )}

      <div className="flex flex-wrap justify-end gap-2">
        <Button variant="ghost" onClick={onClose}>
          Done
        </Button>
        {camera.status === 'error' && <Button onClick={() => void start()}>Try again</Button>}
        <Button
          ref={captureRef}
          variant="primary"
          disabled={camera.status !== 'on' || busy}
          onClick={() => void capture()}
        >
          <ApertureIcon aria-hidden="true" />
          Capture {slot.label.toLowerCase()}
        </Button>
      </div>
    </div>
  );
}
