import { useQuery } from '@tanstack/react-query';
import {
  ArrowCounterClockwiseIcon,
  CameraIcon,
  CameraSlashIcon,
  CircleNotchIcon,
  DotsThreeCircleIcon,
  ImageSquareIcon,
  LockIcon,
  ScanIcon,
  SpeakerHighIcon,
  SpeakerSlashIcon,
  UserGearIcon,
  VideoCameraIcon,
} from '@phosphor-icons/react';
import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { usePreferences } from '@/app/providers/PreferencesProvider';
import { Brand, TextSizeMenu } from '@/components/layout/TopBar';
import { Button, buttonVariants } from '@/components/ui/button';
import { Switch } from '@/components/ui/switch';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { cn } from '@/lib/cn';
import { readStorage, writeStorage } from '@/lib/preferences';
import { formatTime } from '@/lib/time';
import { activityApi, activityKeys, startOfToday } from '@/services/api/activity';
import { peopleApi, peopleKeys } from '@/services/api/people';
import { recognitionApi, type RecognitionResult } from '@/services/api/recognition';
import { calculatePan, ChimePlayer } from '@/services/audio/chimes';
import { useVoice } from '@/services/voice/useVoice';
import { getVoiceService } from '@/services/voice/voiceService';

import { decideAnnouncement, INITIAL_ANNOUNCEMENT_STATE } from './announcement';
import { AnswerCard } from './components/AnswerCard';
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

const quickButton =
  'flex min-h-20 flex-col items-center justify-center gap-0.5 rounded-lg border border-border bg-surface font-semibold text-text shadow-card transition-colors hover:bg-subtle [&_svg]:size-6';
const kbd = 'rounded-xs border border-border-2 px-1 text-xs font-semibold text-text-2';

const CAMERA_STATUS_TEXT = {
  off: 'Camera is off',
  starting: 'Waiting for camera permission…',
  on: 'Camera is on',
  error: 'Camera needs attention',
} as const;

/**
 * 10 frames at this pace cover about 6 s, long enough to hear the spoken direction and follow it.
 * The server checks every frame, so more frames make a slow server slower.
 */
const LIVENESS_FRAME_COUNT = 10;
const LIVENESS_FRAME_INTERVAL_MS = 640;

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
  const [livenessStatus, setLivenessStatus] = useState<'checking' | 'rejected' | null>(null);
  const [autoSnapshot, setAutoSnapshot] = useState(() => readStorage(AUTO_SNAPSHOT_KEY) === 'true');
  const [blinkEnabled, setBlinkEnabled] = useState(false);
  const cameraOn = camera.status === 'on';
  const blink = useEyeBlink(videoRef, cameraOn, blinkEnabled);

  // Suggestions (face crops of people who never consented, #116), names, face photos
  // and history ([I6] #211) are admin-only on the server. Kiosk users never poll for
  // them or see a passcode prompt: the cards just show no face and no "earlier today".
  const { canSeeAdminData } = useAuth();
  const suggestions = useQuery({
    queryKey: ['suggestions', 'unknown'],
    queryFn: ({ signal }) => recognitionApi.suggestions(signal),
    enabled: canSeeAdminData,
    staleTime: SUGGESTION_CHECK_GAP_MS,
    refetchOnWindowFocus: false,
  });
  const topSuggestion = canSeeAdminData ? suggestions.data?.suggestions[0] : undefined;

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
      setLivenessStatus(null);
      if (data.liveness && data.liveness.status !== 'verified') {
        const message =
          data.liveness.status === 'required'
            ? frame.image // only uploads carry their picture
              ? 'AARVI cannot identify a person from a still image. Turn on the camera and follow the spoken live check.'
              : 'The live check ran out of time. Please try again.'
            : 'AARVI could not confirm a live person. Please move away from photos or screens and follow the spoken direction.';
        setNotice(message);
        announcementState.current = INITIAL_ANNOUNCEMENT_STATE;
        clearOverlay(overlayRef.current);
        voice.announce(message, 'urgent');
        return;
      }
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
      if (canSeeAdminData && Date.now() - lastSuggestionCheck.current >= SUGGESTION_CHECK_GAP_MS) {
        lastSuggestionCheck.current = Date.now();
        void suggestions.refetch();
      }
    },
    [autoSnapshot, canSeeAdminData, playChimes, reducedMotion, suggestions, voice],
  );

  const captureFrame = useCallback((): Frame | null => {
    const video = videoRef.current;
    if (!video || camera.status !== 'on') return null;
    captureCanvas.current ??= document.createElement('canvas');
    return captureVideoFrame(video, captureCanvas.current);
  }, [camera.status]);

  const captureLivenessFrames = useCallback(
    async (signal: AbortSignal): Promise<string[]> => {
      const video = videoRef.current;
      if (!video || camera.status !== 'on') throw new Error('The camera is not ready for a live check.');
      const frames: string[] = [];
      await new Promise<void>((resolve) => window.setTimeout(resolve, 900));
      for (let index = 0; index < LIVENESS_FRAME_COUNT; index++) {
        if (signal.aborted) return [];
        const frame = captureVideoFrame(
          video,
          (captureCanvas.current ??= document.createElement('canvas')),
          640,
          0.65,
        );
        if (!frame) throw new Error('The camera did not provide enough frames for the live check.');
        frames.push(frame.dataUrl);
        await new Promise<void>((resolve) => window.setTimeout(resolve, LIVENESS_FRAME_INTERVAL_MS));
      }
      return frames;
    },
    [camera.status],
  );

  const onLivenessPrompt = useCallback(
    (prompt: string) => {
      voice.announce(prompt, 'urgent');
      setNotice('Follow the spoken direction to confirm a live person.');
    },
    [voice],
  );

  const onLivenessStatus = useCallback(
    (status: 'checking' | 'verified' | 'rejected', serverMessage?: string) => {
      if (status === 'checking') {
        setResult(null);
        setLivenessStatus('checking');
        setNotice('Checking the live camera response…');
      } else if (status === 'verified') {
        setLivenessStatus(null);
        setNotice(null);
      } else {
        setLivenessStatus('rejected');
        const message =
          serverMessage ??
          'AARVI could not confirm a live person. Please move away from photos or screens and try the spoken direction again.';
        setNotice(message);
        voice.announce(message, 'urgent');
      }
    },
    [voice],
  );

  const loop = useRecognitionLoop({
    captureFrame,
    captureLivenessFrames,
    onLivenessPrompt,
    onLivenessStatus,
    onResult,
    onError: setNotice,
  });

  // Camera stopped (button, unplugged device or failed start): stop scanning and clear results.
  useEffect(() => {
    resetSession.current = () => {
      loop.stop();
      setResult(null);
      setLivenessStatus(null);
      setNotice(null);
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
      setLivenessStatus(null);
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

  const [moreOpen, setMoreOpen] = useState(false);
  const { muted } = useVoice();
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
    enabled: canSeeAdminData,
  });
  const imageFor = useCallback(
    (personId: number) => people.data?.persons.find((p) => p.id === personId)?.image_url ?? null,
    [people.data],
  );
  const today = useMemo(() => startOfToday(), []);
  const earlier = useQuery({
    queryKey: activityKeys.history({ start: today, limit: 50 }),
    queryFn: ({ signal }) => activityApi.history({ start: today, limit: 50 }, signal),
    enabled: canSeeAdminData,
    refetchInterval: 60_000,
  });
  // The latest sighting of each known person today, newest first.
  const earlierToday = useMemo(() => {
    const seen = new Set<number>();
    return (earlier.data?.logs ?? []).filter((log) => {
      if (log.status !== 'recognized' || log.person_id === null || seen.has(log.person_id)) return false;
      seen.add(log.person_id);
      return true;
    });
  }, [earlier.data]);

  return (
    <div className="flex min-h-dvh flex-col">
      <header className="sticky top-0 z-40 border-b border-border bg-surface/95 backdrop-blur">
        <div className="mx-auto flex h-18 max-w-[90rem] items-center gap-3 px-4 lg:px-7">
          <Brand />
          <p
            role="status"
            aria-live="polite"
            aria-atomic="true"
            data-state={camera.status}
            className={cn(
              'ml-1 hidden items-center gap-2 rounded-full px-3 py-1 text-sm font-semibold sm:flex',
              cameraOn
                ? 'bg-success-soft text-success'
                : camera.status === 'error'
                  ? 'bg-danger-soft text-danger'
                  : 'bg-sunken text-text-2',
            )}
          >
            <span
              aria-hidden="true"
              className={cn(
                'size-2 rounded-full',
                cameraOn ? 'bg-success' : camera.status === 'error' ? 'bg-danger' : 'bg-text-3',
              )}
            />
            {CAMERA_STATUS_TEXT[camera.status]}
            {loop.live && <span> · Keep watching is on</span>}
          </p>
          <div className="ml-auto flex items-center gap-2">
            <label className="relative hidden items-center md:flex">
              <span className="sr-only">Camera</span>
              <VideoCameraIcon
                aria-hidden="true"
                className="pointer-events-none absolute left-3.5 size-5 text-text-2"
              />
              <select
                value={camera.deviceId}
                onChange={(e) => {
                  camera.selectDevice(e.target.value);
                }}
                className="h-12 max-w-64 cursor-pointer rounded-md border border-border-2 bg-surface pr-4 pl-11 font-semibold text-text hover:border-border-3"
              >
                <option value="">Default camera</option>
                {camera.devices.map((d) => (
                  <option key={d.id} value={d.id}>
                    {d.label}
                  </option>
                ))}
              </select>
            </label>
            <TextSizeMenu />
            <Link to="/" className={buttonVariants({ variant: 'secondary' })}>
              <UserGearIcon aria-hidden="true" />
              Care
            </Link>
          </div>
        </div>
      </header>

      <div className="mx-auto grid w-full max-w-[90rem] flex-1 gap-6 px-4 py-5 lg:grid-cols-[minmax(0,1.45fr)_minmax(0,1fr)] lg:px-7 lg:py-6">
        <h1 tabIndex={-1} className="sr-only">
          Who&apos;s here
        </h1>
        <section aria-labelledby="camera-heading" className="flex min-w-0 flex-col gap-3">
          <h2 id="camera-heading" className="sr-only">
            Camera view
          </h2>
          <div className="relative aspect-video overflow-hidden rounded-xl bg-deep shadow-raised">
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
            <div
              aria-hidden="true"
              className="absolute top-3 left-3 flex flex-wrap gap-2 text-sm font-bold text-on-deep"
            >
              <span className="flex items-center gap-1.5 rounded-sm bg-black/55 px-2.5 py-1">
                <span className={cn('size-2 rounded-full', cameraOn ? 'bg-success' : 'bg-text-3')} />
                {cameraOn ? 'Live' : 'Off'}
              </span>
              {loop.live && <span className="rounded-sm bg-black/55 px-2.5 py-1">Keep watching</span>}
              {loop.scanState === 'scanning' && (
                <span className="flex items-center gap-1.5 rounded-sm bg-black/55 px-2.5 py-1">
                  <CircleNotchIcon className="size-4 animate-spin" />
                  Checking
                </span>
              )}
            </div>
            {!cameraOn && (
              <div className="absolute inset-0 flex flex-col items-center justify-center gap-3 p-6 text-center text-on-deep">
                <span className="grid size-16 place-items-center rounded-full bg-white/10">
                  {camera.status === 'starting' ? (
                    <CircleNotchIcon aria-hidden="true" className="size-7 animate-spin" />
                  ) : (
                    <VideoCameraIcon aria-hidden="true" className="size-7" />
                  )}
                </span>
                <p className="font-heading text-2xl font-semibold">
                  {camera.status === 'starting' ? 'Starting camera…' : 'Camera is off'}
                </p>
                <p className="max-w-sm text-on-deep-2">
                  {camera.status === 'starting'
                    ? 'Allow camera access if your browser asks.'
                    : 'The camera view stays on this device.'}
                </p>
                {camera.status !== 'starting' && (
                  <Button variant="primary" size="lg" onClick={toggleCamera}>
                    <VideoCameraIcon aria-hidden="true" />
                    Start camera
                  </Button>
                )}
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

          <div className="flex flex-wrap items-center gap-2">
            {(cameraOn || camera.status === 'starting') && (
              <Button size="sm" onClick={toggleCamera}>
                <CameraSlashIcon aria-hidden="true" />
                Stop camera
              </Button>
            )}
            {earlierToday.length > 0 && (
              <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2">
                <span className="text-sm text-text-2">Earlier today:</span>
                <ul className="flex flex-wrap gap-2">
                  {earlierToday.slice(0, 4).map((log) => (
                    <li
                      key={log.id}
                      className="flex items-center gap-2 rounded-full border border-border bg-surface py-1 pr-3 pl-1 text-sm font-semibold text-text"
                    >
                      <PersonAvatar
                        src={imageFor(log.person_id ?? 0)}
                        personId={log.person_id ?? undefined}
                        className="size-7"
                      />
                      {log.person_name} · {formatTime(log.timestamp)}
                    </li>
                  ))}
                </ul>
              </div>
            )}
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

        <div className="flex min-w-0 flex-col gap-3">
          <AnswerCard
            result={result}
            cameraOn={cameraOn}
            scanning={loop.scanState === 'scanning'}
            livenessStatus={livenessStatus}
            imageFor={imageFor}
            onRepeat={() => {
              voice.repeat();
            }}
          />
          <div className="grid grid-cols-3 gap-2.5">
            <button
              type="button"
              className={quickButton}
              onClick={() => {
                voice.repeat();
              }}
            >
              <ArrowCounterClockwiseIcon aria-hidden="true" />
              Repeat
              <kbd aria-hidden="true" className={kbd}>
                R
              </kbd>
            </button>
            <button
              type="button"
              aria-pressed={muted}
              className={cn(quickButton, muted && 'border-text bg-text text-surface hover:bg-text')}
              onClick={() => {
                voice.setMuted(!muted);
              }}
            >
              {muted ? <SpeakerSlashIcon aria-hidden="true" /> : <SpeakerHighIcon aria-hidden="true" />}
              <span>
                Mute <span className="sr-only">voice</span>
              </span>
              <kbd aria-hidden="true" className={kbd}>
                M
              </kbd>
            </button>
            <button
              type="button"
              aria-expanded={moreOpen}
              aria-controls="live-more"
              className={cn(quickButton, moreOpen && 'border-text')}
              onClick={() => {
                setMoreOpen((open) => !open);
              }}
            >
              <DotsThreeCircleIcon aria-hidden="true" />
              More
            </button>
          </div>
          <Button
            variant="primary"
            className="h-24 rounded-xl text-3xl font-bold [&_svg]:size-8"
            disabled={!cameraOn || loop.scanState === 'scanning' || loop.live}
            aria-keyshortcuts="Space"
            onClick={() => void loop.scanOnce()}
          >
            <ScanIcon aria-hidden="true" />
            Who&apos;s here?
            <kbd
              aria-hidden="true"
              className="rounded-xs border border-current/40 px-1.5 text-xs font-semibold"
            >
              Space
            </kbd>
          </Button>
          <Switch
            label={<strong>Keep watching</strong>}
            description="Checks about once a second and speaks only when the answer changes."
            disabled={!cameraOn}
            checked={loop.live}
            className="px-1 py-1"
            onChange={(e) => {
              loop.setLive(e.target.checked);
            }}
          />

          <div id="live-more" hidden={!moreOpen} className="flex flex-col gap-4">
            <div className="flex flex-col gap-3 rounded-lg border border-border bg-surface p-4 shadow-card">
              <div className="flex flex-wrap gap-2">
                <label
                  className={cn(
                    buttonVariants({ variant: 'secondary', size: 'sm' }),
                    'cursor-pointer has-focus-visible:outline-3 has-focus-visible:outline-(--c-focus)',
                  )}
                >
                  <ImageSquareIcon aria-hidden="true" />
                  Check a photo instead
                  <input
                    ref={uploadRef}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    className="sr-only"
                    onChange={(e) => void onUpload(e.target.files?.[0])}
                  />
                </label>
                <Button
                  size="sm"
                  disabled={!cameraOn}
                  onClick={() => {
                    if (videoRef.current) saveSnapshot(videoRef.current, overlayRef.current);
                  }}
                >
                  <CameraIcon aria-hidden="true" />
                  Save snapshot
                </Button>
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
                <span className="hidden sm:inline">Shortcuts: Space checks, C camera, M mute, R repeat.</span>
              </p>
            </div>
            <ResultsPanel
              result={result}
              cameraOn={cameraOn}
              scanning={loop.scanState === 'scanning'}
              blink={{
                enabled: blinkEnabled,
                onToggle: setBlinkEnabled,
                count: blink.count,
                faces: blink.faces,
                status: blink.status,
              }}
            />
            <VoicePanel quickControls={false} />
          </div>
        </div>
      </div>
      <LiveAnnouncer />
    </div>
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
