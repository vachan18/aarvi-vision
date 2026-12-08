import { useQuery } from '@tanstack/react-query';
import {
  CameraIcon,
  CameraSlashIcon,
  CircleNotchIcon,
  ImageSquareIcon,
  LockIcon,
  ScanIcon,
  UserFocusIcon,
  VideoCameraIcon,
} from '@phosphor-icons/react';
import { useCallback, useEffect, useRef, useState } from 'react';

import { useAuth } from '@/app/providers/AuthProvider';
import { usePreferences } from '@/app/providers/PreferencesProvider';
import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { SelectField } from '@/components/ui/select-field';
import { Switch } from '@/components/ui/switch';
import { cn } from '@/lib/cn';
import { readStorage, writeStorage } from '@/lib/preferences';
import { recognitionApi, type RecognitionResult } from '@/services/api/recognition';
import { calculatePan, ChimePlayer } from '@/services/audio/chimes';
import { useVoice } from '@/services/voice/useVoice';
import { getVoiceService } from '@/services/voice/voiceService';

import { decideAnnouncement, INITIAL_ANNOUNCEMENT_STATE } from './announcement';
import { ResultsPanel } from './components/ResultsPanel';
import { UnknownVisitorBanner } from './components/UnknownVisitorBanner';
import { VoicePanel } from './components/VoicePanel';
import { captureVideoFrame, loadImageFile, type Frame } from './frames';
import { clearOverlay, drawDetections, saveSnapshot, type BoxMemory } from './overlay';
import { useCamera } from '@/hooks/useCamera';
import { useEyeBlink } from './useEyeBlink';
import { useLiveShortcuts } from './useLiveShortcuts';
import { useRecognitionLoop, type ScanOutcome } from './useRecognitionLoop';

const AUTO_SNAPSHOT_KEY = 'ai_person_auto_snapshot';
const AUTO_SNAPSHOT_MIN_SIMILARITY = 0.7;
const AUTO_SNAPSHOT_GAP_MS = 8000;
const SUGGESTION_CHECK_GAP_MS = 5000;

const CAMERA_STATUS_TEXT = {
  off: 'Camera is off',
  starting: 'Waiting for camera permission…',
  on: 'Camera is on',
  error: 'Camera needs attention',
} as const;

export function LiveVisionPage() {
  const videoRef = useRef<HTMLVideoElement>(null);
  const overlayRef = useRef<HTMLCanvasElement>(null);
  const captureCanvas = useRef<HTMLCanvasElement | null>(null);
  const uploadRef = useRef<HTMLInputElement>(null);
  const boxes = useRef<BoxMemory>(new Map());
  const announcementState = useRef(INITIAL_ANNOUNCEMENT_STATE);
  const chimes = useRef<ChimePlayer | null>(null);
  const lastAutoSnapshot = useRef(0);
  const lastSuggestionCheck = useRef(0);

  // Set after the recognition loop exists; called when the camera stops for any reason.
  const resetSession = useRef<() => void>(() => undefined);
  const camera = useCamera(videoRef, {
    onStop: () => {
      resetSession.current();
    },
  });
  const { reducedMotion } = usePreferences();
  const voice = getVoiceService();
  const [result, setResult] = useState<RecognitionResult | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [autoSnapshot, setAutoSnapshot] = useState(() => readStorage(AUTO_SNAPSHOT_KEY) === 'true');
  const [blinkEnabled, setBlinkEnabled] = useState(false);
  const cameraOn = camera.status === 'on';
  const blink = useEyeBlink(videoRef, cameraOn, blinkEnabled);

  // Suggestions carry face crops of people who never consented, so the server
  // returns them to admins only (#116). Kiosk users never poll or see a prompt.
  const { status: authStatus } = useAuth();
  const canReviewSuggestions =
    authStatus !== undefined && (authStatus.is_admin || !authStatus.admin_protection_enabled);
  const suggestions = useQuery({
    queryKey: ['suggestions', 'unknown'],
    queryFn: ({ signal }) => recognitionApi.suggestions(signal),
    enabled: canReviewSuggestions,
    staleTime: SUGGESTION_CHECK_GAP_MS,
    refetchOnWindowFocus: false,
  });
  const topSuggestion = canReviewSuggestions ? suggestions.data?.suggestions[0] : undefined;

  const playChimes = useCallback((outcome: ScanOutcome) => {
    chimes.current ??= new ChimePlayer();
    const faces = outcome.result.faces;
    const recognized = faces.find((f) => f.status === 'recognized');
    const unknown = faces.find((f) => f.status === 'unknown');
    if (recognized) {
      chimes.current.playMatch(
        recognized.person_id,
        calculatePan(recognized.box.x, recognized.box.width, outcome.frame.width),
      );
    } else if (unknown) {
      chimes.current.playUnknown(calculatePan(unknown.box.x, unknown.box.width, outcome.frame.width));
    }
  }, []);

  const onResult = useCallback(
    (outcome: ScanOutcome) => {
      const { result: data, frame } = outcome;
      setResult(data);
      setNotice(null);
      if (overlayRef.current) {
        drawDetections(
          overlayRef.current,
          data.faces,
          frame.width,
          frame.height,
          boxes.current,
          reducedMotion,
          frame.image,
        );
      }

      const decision = decideAnnouncement(
        announcementState.current,
        data,
        Date.now(),
        voice.getSnapshot().settings.cooldownMs,
      );
      announcementState.current = decision.next;
      if (decision.speak) voice.announce(decision.speak, decision.urgent ? 'urgent' : 'normal');
      playChimes(outcome);

      const best = data.faces.find((f) => f.status === 'recognized');
      if (
        autoSnapshot &&
        best &&
        best.similarity >= AUTO_SNAPSHOT_MIN_SIMILARITY &&
        Date.now() - lastAutoSnapshot.current >= AUTO_SNAPSHOT_GAP_MS &&
        videoRef.current
      ) {
        lastAutoSnapshot.current = Date.now();
        saveSnapshot(videoRef.current, overlayRef.current);
      }

      // Check for a recurring unknown visitor at most every 5 seconds.
      if (canReviewSuggestions && Date.now() - lastSuggestionCheck.current >= SUGGESTION_CHECK_GAP_MS) {
        lastSuggestionCheck.current = Date.now();
        void suggestions.refetch();
      }
    },
    [autoSnapshot, canReviewSuggestions, playChimes, reducedMotion, suggestions, voice],
  );

  const captureFrame = useCallback((): Frame | null => {
    const video = videoRef.current;
    if (!video || camera.status !== 'on') return null;
    captureCanvas.current ??= document.createElement('canvas');
    return captureVideoFrame(video, captureCanvas.current);
  }, [camera.status]);

  const loop = useRecognitionLoop({
    captureFrame,
    onResult,
    onError: setNotice,
  });

  // Camera stopped (button, unplugged device or failed start): stop scanning and clear results.
  useEffect(() => {
    resetSession.current = () => {
      loop.stop();
      setResult(null);
      boxes.current.clear();
      clearOverlay(overlayRef.current);
      announcementState.current = INITIAL_ANNOUNCEMENT_STATE;
    };
  });

  // Leaving the page silences AARVI.
  useEffect(
    () => () => {
      voice.stop();
    },
    [voice],
  );

  const toggleCamera = () => {
    chimes.current ??= new ChimePlayer();
    chimes.current.unlock(); // a user gesture: allow chimes to play
    if (camera.status === 'on' || camera.status === 'starting') camera.stop();
    else void camera.start();
  };

  const onUpload = async (file: File | undefined) => {
    if (!file) return;
    try {
      const frame = await loadImageFile(file);
      clearOverlay(overlayRef.current);
      await loop.scanFrame(frame);
    } catch (error) {
      setNotice(error instanceof Error ? error.message : 'The image could not be read.');
    } finally {
      if (uploadRef.current) uploadRef.current.value = '';
    }
  };

  useLiveShortcuts({
    scan: () => {
      if (cameraOn) void loop.scanOnce();
    },
    toggleCamera,
    toggleMute: () => {
      voice.setMuted(!voice.getSnapshot().muted);
    },
    repeat: () => {
      voice.repeat();
    },
  });

  const modeBadge = loop.live
    ? { tone: 'success' as const, text: 'Continuous recognition on' }
    : loop.scanState === 'scanning'
      ? { tone: 'accent' as const, text: 'Checking this view…' }
      : cameraOn
        ? { tone: 'neutral' as const, text: 'Camera ready' }
        : { tone: 'neutral' as const, text: 'Ready when you are' };

  return (
    <>
      <PageHeader
        eyebrow="Live Vision"
        title="Live Vision"
        icon={UserFocusIcon}
        lead="Point the camera at the people around you. AARVI recognises registered people and says who is nearby. Everything is processed by AARVI itself."
        actions={
          <>
            <label
              className={cn(
                buttonVariants({ variant: 'secondary' }),
                'cursor-pointer focus-within:outline-2 focus-within:outline-accent',
              )}
            >
              <ImageSquareIcon aria-hidden="true" />
              Recognize from photo
              <input
                ref={uploadRef}
                type="file"
                accept="image/jpeg,image/png,image/webp"
                className="sr-only"
                onChange={(e) => void onUpload(e.target.files?.[0])}
              />
            </label>
            <Button
              disabled={!cameraOn}
              onClick={() => {
                if (videoRef.current) saveSnapshot(videoRef.current, overlayRef.current);
              }}
            >
              <CameraIcon aria-hidden="true" />
              Save snapshot
            </Button>
          </>
        }
      />

      <div className="grid gap-6 xl:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
        <section aria-labelledby="camera-heading" className="flex flex-col gap-4">
          <h2 id="camera-heading" className="sr-only">
            Camera view
          </h2>
          <div className="relative aspect-video overflow-hidden rounded-lg border border-border bg-sunken">
            <video
              ref={videoRef}
              playsInline
              muted
              aria-label="Live camera preview"
              className={cn('absolute inset-0 size-full object-contain', !cameraOn && 'invisible')}
            />
            <canvas
              ref={overlayRef}
              aria-hidden="true"
              className={cn(
                'pointer-events-none absolute inset-0 size-full object-contain',
                !cameraOn && !result && 'hidden',
              )}
            />
            <div className="absolute top-3 left-3 flex flex-wrap gap-2">
              <Badge tone={modeBadge.tone}>{modeBadge.text}</Badge>
              {loop.scanState === 'scanning' && (
                <Badge tone="accent">
                  <CircleNotchIcon aria-hidden="true" className="animate-spin" />
                  Checking
                </Badge>
              )}
            </div>
            {!cameraOn && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center">
                <span className="flex size-16 items-center justify-center rounded-full border border-accent-line bg-accent-soft">
                  {camera.status === 'starting' ? (
                    <CircleNotchIcon aria-hidden="true" className="size-7 animate-spin text-accent-text" />
                  ) : (
                    <VideoCameraIcon aria-hidden="true" className="size-7 text-accent-text" />
                  )}
                </span>
                <p className="text-xl font-semibold text-text">
                  {camera.status === 'starting' ? 'Starting camera…' : 'Camera is off'}
                </p>
                <p className="max-w-sm text-text-2">
                  {camera.status === 'starting'
                    ? 'Allow camera access if your browser asks.'
                    : 'Select Start camera when you’re ready. Your camera view stays on this device.'}
                </p>
              </div>
            )}
          </div>

          {camera.error && (
            <p
              role="alert"
              className="rounded-md border border-danger bg-danger-soft p-3 text-base text-text"
            >
              {camera.error}
            </p>
          )}
          {notice && (
            <p
              role="status"
              className="rounded-md border border-warning bg-warning-soft p-3 text-base text-text"
            >
              {notice}
            </p>
          )}

          <div className="flex flex-col gap-4 rounded-lg border border-border bg-surface p-4">
            <div className="flex flex-wrap items-end gap-3">
              <p
                role="status"
                aria-live="polite"
                aria-atomic="true"
                data-state={camera.status}
                className="flex h-10 items-center gap-2 rounded-md border border-border bg-raised px-3 text-sm text-text"
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    'size-2 rounded-full',
                    cameraOn ? 'bg-success' : camera.status === 'error' ? 'bg-danger' : 'bg-text-3',
                  )}
                />
                {CAMERA_STATUS_TEXT[camera.status]}
              </p>
              {cameraOn || camera.status === 'starting' ? (
                <Button onClick={toggleCamera}>
                  <CameraSlashIcon aria-hidden="true" />
                  Stop camera
                </Button>
              ) : (
                <Button variant="primary" onClick={toggleCamera}>
                  <VideoCameraIcon aria-hidden="true" />
                  Start camera
                </Button>
              )}
              <SelectField
                label="Camera"
                className="w-56"
                value={camera.deviceId}
                onChange={(e) => {
                  camera.selectDevice(e.target.value);
                }}
                options={[
                  { value: '', label: 'Default camera' },
                  ...camera.devices.map((d) => ({ value: d.id, label: d.label })),
                ]}
              />
            </div>

            <div className="flex flex-wrap items-center gap-x-6 gap-y-3">
              <Button
                variant="primary"
                size="lg"
                disabled={!cameraOn || loop.scanState === 'scanning' || loop.live}
                onClick={() => void loop.scanOnce()}
              >
                <ScanIcon aria-hidden="true" />
                Recognize faces
              </Button>
              <Switch
                label="Recognize continuously"
                description="Checks about once a second while the camera is on."
                disabled={!cameraOn}
                checked={loop.live}
                onChange={(e) => {
                  loop.setLive(e.target.checked);
                }}
              />
            </div>
            <Switch
              label="Auto-save a snapshot on a confident match"
              description="Saves a picture when someone is recognised with 70% similarity or more, at most every 8 seconds."
              checked={autoSnapshot}
              onChange={(e) => {
                setAutoSnapshot(e.target.checked);
                writeStorage(AUTO_SNAPSHOT_KEY, String(e.target.checked));
              }}
            />
            <p className="flex items-center gap-2 text-sm text-text-2">
              <LockIcon aria-hidden="true" className="size-4" />
              Frames never leave this device or the server running AARVI.
              <span className="hidden sm:inline">Shortcuts: Space scans, C camera, M mute, R repeat.</span>
            </p>
          </div>

          {topSuggestion && (
            <UnknownVisitorBanner
              key={topSuggestion.cluster_id}
              suggestion={topSuggestion}
              onRegistered={(name, personId) => {
                voice.announce(`Registered ${name}.`, 'urgent');
                chimes.current?.playMatch(personId);
              }}
            />
          )}
        </section>

        <div className="flex flex-col gap-6">
          <ResultsPanel
            result={result}
            cameraOn={cameraOn}
            scanning={loop.scanState === 'scanning'}
            blink={{
              enabled: blinkEnabled,
              onToggle: setBlinkEnabled,
              count: blink.count,
              status: blink.status,
            }}
          />
          <VoicePanel />
        </div>
      </div>

      <LiveAnnouncer />
    </>
  );
}

/**
 * In screen-reader mode AARVI does not speak; each announcement goes to this
 * polite live region instead. In spoken mode the region is silent, so screen
 * reader users do not hear every result twice.
 */
function LiveAnnouncer() {
  const { settings, lastMessage, messageId } = useVoice();
  const aria = settings.mode === 'aria';
  return (
    <div className="sr-only" role="status" aria-live={aria ? 'polite' : 'off'} aria-atomic="true">
      {aria ? <span key={messageId}>{lastMessage}</span> : null}
    </div>
  );
}
