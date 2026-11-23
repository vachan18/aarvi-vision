import { act, renderHook } from '@testing-library/react';
import { createRef } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import { describeCameraError, useCamera } from '@/hooks/useCamera';

function fakeStream() {
  const track = { stop: vi.fn(), onended: null as null | (() => void), kind: 'video' };
  const stream = { getTracks: () => [track], getVideoTracks: () => [track] } as unknown as MediaStream;
  return { stream, track };
}

function installMediaDevices(getUserMedia: (c: MediaStreamConstraints) => Promise<MediaStream>) {
  const media = {
    getUserMedia: vi.fn(getUserMedia),
    enumerateDevices: vi.fn(() =>
      Promise.resolve([{ kind: 'videoinput', deviceId: 'cam-1', label: 'Front camera' } as MediaDeviceInfo]),
    ),
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
  };
  Object.defineProperty(navigator, 'mediaDevices', { configurable: true, value: media });
  return media;
}

function setup(onStop = vi.fn()) {
  const video = document.createElement('video');
  video.play = vi.fn(() => Promise.resolve());
  const ref = createRef<HTMLVideoElement>() as { current: HTMLVideoElement | null };
  ref.current = video;
  const hook = renderHook(() => useCamera(ref, { onStop }));
  return { hook, video, onStop };
}

afterEach(() => {
  Reflect.deleteProperty(navigator, 'mediaDevices');
});

describe('useCamera', () => {
  it('starts the camera, shows it in the video, and lists devices', async () => {
    const { stream } = fakeStream();
    const media = installMediaDevices(() => Promise.resolve(stream));
    const { hook, video } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    expect(hook.result.current.status).toBe('on');
    expect(video.srcObject).toBe(stream);
    expect(media.getUserMedia).toHaveBeenCalledWith({
      video: { width: { ideal: 1280 }, height: { ideal: 720 } },
      audio: false,
    });
    expect(hook.result.current.devices).toEqual([{ id: 'cam-1', label: 'Front camera' }]);
  });

  it('stop releases every track and reports the stop', async () => {
    const { stream, track } = fakeStream();
    installMediaDevices(() => Promise.resolve(stream));
    const { hook, video, onStop } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    act(() => {
      hook.result.current.stop();
    });
    expect(track.stop).toHaveBeenCalled();
    expect(video.srcObject).toBeNull();
    expect(hook.result.current.status).toBe('off');
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('discards a permission grant that arrives after the user pressed Stop', async () => {
    const { stream, track } = fakeStream();
    let grant!: (s: MediaStream) => void;
    installMediaDevices(() => new Promise((resolve) => (grant = resolve)));
    const { hook, video } = setup();
    let starting!: Promise<void>;
    act(() => {
      starting = hook.result.current.start();
    });
    expect(hook.result.current.status).toBe('starting');
    act(() => {
      hook.result.current.stop();
    });
    await act(async () => {
      grant(stream);
      await starting;
    });
    expect(track.stop).toHaveBeenCalled();
    expect(video.srcObject).toBeNull();
    expect(hook.result.current.status).toBe('off');
  });

  it('explains a blocked permission and reports the stop', async () => {
    installMediaDevices(() => Promise.reject(new DOMException('denied', 'NotAllowedError')));
    const { hook, onStop } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    expect(hook.result.current.status).toBe('error');
    expect(hook.result.current.error).toMatch(/Camera access was blocked/);
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('handles an unplugged camera', async () => {
    const { stream, track } = fakeStream();
    installMediaDevices(() => Promise.resolve(stream));
    const { hook, onStop } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    act(() => {
      track.onended?.();
    });
    expect(hook.result.current.status).toBe('error');
    expect(hook.result.current.error).toMatch(/disconnected/);
    expect(onStop).toHaveBeenCalledOnce();
  });

  it('releases the camera when the page unmounts', async () => {
    const { stream, track } = fakeStream();
    installMediaDevices(() => Promise.resolve(stream));
    const { hook } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    hook.unmount();
    expect(track.stop).toHaveBeenCalled();
  });

  it('explains when the browser has no camera API (for example an insecure address)', async () => {
    const { hook } = setup();
    await act(async () => {
      await hook.result.current.start();
    });
    expect(hook.result.current.status).toBe('error');
    expect(hook.result.current.error).toMatch(/camera access/i);
  });

  it('maps each camera error to plain advice', () => {
    expect(describeCameraError(new DOMException('', 'NotFoundError'))).toMatch(/No camera was found/);
    expect(describeCameraError(new DOMException('', 'NotReadableError'))).toMatch(/in use by another app/);
    expect(describeCameraError(new Error('?'))).toMatch(/unexpected problem/);
  });
});
