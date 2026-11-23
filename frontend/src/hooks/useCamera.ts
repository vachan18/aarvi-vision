import { useCallback, useEffect, useRef, useState, type RefObject } from 'react';

/**
 * Webcam access (port of app/static/js/camera.js). The camera is requested only
 * when the user asks for it; frames are never stored. Stopping, unmounting,
 * leaving the page or losing the device always releases the camera.
 */

export type CameraStatus = 'off' | 'starting' | 'on' | 'error';

export interface CameraDevice {
  id: string;
  label: string;
}

export interface CameraState {
  status: CameraStatus;
  error: string | null;
  devices: CameraDevice[];
  deviceId: string;
}

export function describeCameraError(error: unknown): string {
  const name = error instanceof DOMException || error instanceof Error ? error.name : '';
  switch (name) {
    case 'NotAllowedError':
    case 'SecurityError':
    case 'PermissionDeniedError':
      return 'Camera access was blocked. Allow camera access for this site in your browser settings (the camera icon in the address bar), then select Start camera again.';
    case 'NotFoundError':
    case 'DevicesNotFoundError':
    case 'OverconstrainedError':
      return 'No camera was found. Connect a webcam, check that it is enabled in your system privacy settings, then select Start camera again.';
    case 'NotReadableError':
    case 'TrackStartError':
    case 'AbortError':
      return 'The camera could not be started. It may be in use by another app, such as a video call. Close that app and select Start camera again.';
    default:
      return 'The camera could not be started because of an unexpected problem. Reload the page and try again.';
  }
}

export function unsupportedCameraMessage(): string {
  if (!window.isSecureContext) {
    return 'This browser blocks camera access on this address. Open AARVI at http://127.0.0.1:5000 or http://localhost:5000 on this computer, or over HTTPS.';
  }
  return 'This browser does not support camera access. Use a recent version of Edge, Chrome, Firefox or Safari.';
}

/** navigator.mediaDevices is missing on insecure origins and old browsers, whatever the DOM types say. */
function mediaDevices(): MediaDevices | undefined {
  return (navigator as Navigator & { mediaDevices?: MediaDevices }).mediaDevices;
}

interface Options {
  /** Called whenever the camera stops: Stop, a disconnected device, or a failed start. */
  onStop?: () => void;
}

export function useCamera(videoRef: RefObject<HTMLVideoElement | null>, { onStop }: Options = {}) {
  const [state, setState] = useState<CameraState>({ status: 'off', error: null, devices: [], deviceId: '' });
  const streamRef = useRef<MediaStream | null>(null);
  // A start is valid only while its id is current; stop/unmount bump it so late permission results are discarded.
  const requests = useRef({ current: 0 });
  const deviceIdRef = useRef('');
  const onStopRef = useRef(onStop);
  useEffect(() => {
    onStopRef.current = onStop;
  });

  const release = useCallback(() => {
    const stream = streamRef.current;
    if (stream) {
      for (const track of stream.getTracks()) {
        track.onended = null;
        track.stop();
      }
      streamRef.current = null;
    }
    if (videoRef.current) videoRef.current.srcObject = null;
  }, [videoRef]);

  const refreshDevices = useCallback(async () => {
    const media = mediaDevices();
    if (!media) return;
    try {
      const all = await media.enumerateDevices();
      const devices = all
        .filter((d) => d.kind === 'videoinput')
        .map((d, index) => ({ id: d.deviceId, label: d.label || `Camera ${index + 1}` }));
      setState((s) => ({ ...s, devices }));
    } catch {
      /* the list is optional */
    }
  }, []);

  const start = useCallback(async () => {
    const media = mediaDevices();
    if (!media) {
      setState((s) => ({ ...s, status: 'error', error: unsupportedCameraMessage() }));
      return;
    }
    release();
    const counter = requests.current;
    const request = ++counter.current;
    setState((s) => ({ ...s, status: 'starting', error: null }));
    const video: MediaTrackConstraints = { width: { ideal: 1280 }, height: { ideal: 720 } };
    if (deviceIdRef.current) video.deviceId = { exact: deviceIdRef.current };
    try {
      const stream = await media.getUserMedia({ video, audio: false });
      if (request !== counter.current) {
        // Stopped (or restarted) while the permission prompt was open.
        for (const track of stream.getTracks()) track.stop();
        return;
      }
      streamRef.current = stream;
      for (const track of stream.getVideoTracks()) {
        track.onended = () => {
          counter.current++;
          release();
          setState((s) => ({
            ...s,
            status: 'error',
            error:
              'The camera was disconnected or stopped unexpectedly. Reconnect it, then select Start camera.',
          }));
          onStopRef.current?.();
        };
      }
      const element = videoRef.current;
      if (element) {
        element.srcObject = stream;
        element.play().catch(() => {
          /* muted autoplay: benign interruptions are fine */
        });
      }
      setState((s) => ({ ...s, status: 'on', error: null }));
      void refreshDevices(); // labels become available once permission is granted
    } catch (error) {
      if (request !== counter.current) return;
      release();
      setState((s) => ({ ...s, status: 'error', error: describeCameraError(error) }));
      onStopRef.current?.();
    }
  }, [refreshDevices, release, videoRef]);

  const stop = useCallback(() => {
    requests.current.current++;
    release();
    setState((s) => ({ ...s, status: 'off', error: null }));
    onStopRef.current?.();
  }, [release]);

  const selectDevice = useCallback(
    (deviceId: string) => {
      deviceIdRef.current = deviceId;
      setState((s) => ({ ...s, deviceId }));
      // Switch the running camera straight away.
      if (streamRef.current) void start();
    },
    [start],
  );

  useEffect(() => {
    const counter = requests.current;
    void refreshDevices();
    const media = mediaDevices();
    const onChange = () => void refreshDevices();
    media?.addEventListener('devicechange', onChange);
    const onPageHide = () => {
      counter.current++;
      release();
    };
    window.addEventListener('pagehide', onPageHide);
    return () => {
      media?.removeEventListener('devicechange', onChange);
      window.removeEventListener('pagehide', onPageHide);
      // Leaving Live Vision always releases the camera.
      counter.current++;
      release();
    };
  }, [refreshDevices, release]);

  return { ...state, start, stop, selectDevice };
}
