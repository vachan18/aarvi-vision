import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { CHANNEL_NAME, LOCK_NAME, ServerEventsRelay, type RelayEnvironment } from './serverEvents';

// ---- Fakes shared by every "tab" in a test -----------------------------------------

class FakeEventSource {
  static instances: FakeEventSource[] = [];
  readyState = 0;
  closed = false;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, ((event: MessageEvent) => void)[]>();
  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }
  addEventListener(type: string, listener: (event: MessageEvent) => void) {
    this.listeners.set(type, [...(this.listeners.get(type) ?? []), listener]);
  }
  close() {
    this.closed = true;
    this.readyState = 2;
  }
  emit(type: string, data: unknown) {
    for (const listener of this.listeners.get(type) ?? [])
      listener(new MessageEvent(type, { data: typeof data === 'string' ? data : JSON.stringify(data) }));
  }
  fail(readyState: number) {
    this.readyState = readyState;
    this.onerror?.();
  }
  static get open() {
    return FakeEventSource.instances.filter((s) => !s.closed);
  }
}

class FakeChannel {
  static all: FakeChannel[] = [];
  onmessage: ((event: MessageEvent) => void) | null = null;
  closed = false;
  constructor(readonly name: string) {
    FakeChannel.all.push(this);
  }
  postMessage(data: unknown) {
    // Like the real API: delivered to every other open channel with the same name.
    for (const other of FakeChannel.all)
      if (other !== this && !other.closed && other.name === this.name)
        other.onmessage?.(new MessageEvent('message', { data }));
  }
  close() {
    this.closed = true;
  }
}

/** A single exclusive lock queue, enough to model leader election. */
function fakeLocks() {
  let held = false;
  const waiting: { run: () => void; signal?: AbortSignal; reject: (e: unknown) => void }[] = [];
  const grantNext = () => {
    const next = waiting.shift();
    if (next) next.run();
  };
  const manager = {
    request: vi.fn(
      (name: string, options: { signal?: AbortSignal }, callback: () => Promise<void> | undefined) =>
        new Promise<void>((resolve, reject) => {
          expect(name).toBe(LOCK_NAME);
          const entry = {
            signal: options.signal,
            reject,
            run: () => {
              held = true;
              void Promise.resolve(callback()).then(() => {
                held = false;
                resolve();
                grantNext();
              });
            },
          };
          options.signal?.addEventListener('abort', () => {
            const index = waiting.indexOf(entry);
            if (index !== -1) {
              waiting.splice(index, 1);
              reject(new DOMException('aborted', 'AbortError'));
            }
          });
          if (held) waiting.push(entry);
          else entry.run();
        }),
    ),
  };
  return manager as unknown as LockManager;
}

function environment(overrides: Partial<RelayEnvironment> = {}): RelayEnvironment {
  return {
    EventSource: FakeEventSource as unknown as typeof EventSource,
    BroadcastChannel: FakeChannel as unknown as typeof BroadcastChannel,
    locks: undefined,
    random: () => 0.5,
    target: new EventTarget(),
    ...overrides,
  };
}

const flush = () => vi.advanceTimersByTimeAsync(0);

beforeEach(() => {
  vi.useFakeTimers();
  FakeEventSource.instances = [];
  FakeChannel.all = [];
});
afterEach(() => {
  vi.useRealTimers();
});

describe('ServerEventsRelay', () => {
  it('opens one connection for two tabs and relays events to the follower', async () => {
    const locks = fakeLocks();
    const tabA = new ServerEventsRelay(environment({ locks }));
    const tabB = new ServerEventsRelay(environment({ locks }));
    const onA = vi.fn();
    const onB = vi.fn();
    tabA.subscribe('person_created', onA);
    tabB.subscribe('person_created', onB);
    await flush();

    expect(FakeEventSource.open).toHaveLength(1);
    expect(FakeEventSource.open[0]!.url).toBe('/api/events');
    expect(tabA.leader).toBe(true);
    expect(tabB.leader).toBe(false);
    expect(FakeChannel.all.every((c) => c.name === CHANNEL_NAME)).toBe(true);

    FakeEventSource.open[0]!.emit('person_created', { person_id: 7, name: 'Asha' });
    expect(onA).toHaveBeenCalledOnce();
    expect(onA).toHaveBeenCalledWith({ person_id: 7, name: 'Asha' });
    expect(onB).toHaveBeenCalledOnce();
    expect(onB).toHaveBeenCalledWith({ person_id: 7, name: 'Asha' });
  });

  it('hands leadership to a waiting tab when the leader stops listening', async () => {
    const locks = fakeLocks();
    const tabA = new ServerEventsRelay(environment({ locks }));
    const tabB = new ServerEventsRelay(environment({ locks }));
    const offA = tabA.subscribe('database_updated', vi.fn());
    const onB = vi.fn();
    tabB.subscribe('database_updated', onB);
    await flush();
    const first = FakeEventSource.open[0]!;

    offA();
    await vi.advanceTimersByTimeAsync(2000); // grace period, then stop
    expect(first.closed).toBe(true);
    expect(tabB.leader).toBe(true);
    expect(FakeEventSource.open).toHaveLength(1);

    FakeEventSource.open[0]!.emit('database_updated', { action: 'auto_purge', count: 1 });
    expect(onB).toHaveBeenCalledOnce();
  });

  it('keeps the connection when a page hands over to another live page within the grace period', async () => {
    const relay = new ServerEventsRelay(environment({ locks: fakeLocks() }));
    const off = relay.subscribe('person_created', vi.fn());
    await flush();
    off();
    relay.subscribe('person_created', vi.fn());
    await vi.advanceTimersByTimeAsync(5000);
    expect(FakeEventSource.instances).toHaveLength(1);
    expect(FakeEventSource.open).toHaveLength(1);
  });

  it('backs off with jitter when the server refuses the stream, but not on a normal reconnect', async () => {
    const relay = new ServerEventsRelay(environment());
    relay.subscribe('alert', vi.fn());
    const first = FakeEventSource.open[0]!;

    first.fail(0); // CONNECTING: the browser retries by itself
    await vi.advanceTimersByTimeAsync(60_000);
    expect(FakeEventSource.instances).toHaveLength(1);

    first.fail(2); // CLOSED, e.g. 503 at the subscriber cap
    await vi.advanceTimersByTimeAsync(3749);
    expect(FakeEventSource.instances).toHaveLength(1);
    await vi.advanceTimersByTimeAsync(1); // 5000/2 + 0.5 * 5000/2 = 3750 ms
    expect(FakeEventSource.instances).toHaveLength(2);

    FakeEventSource.instances[1]!.fail(2); // the next delay doubles: 7500 ms
    await vi.advanceTimersByTimeAsync(7499);
    expect(FakeEventSource.instances).toHaveLength(2);
    await vi.advanceTimersByTimeAsync(1);
    expect(FakeEventSource.instances).toHaveLength(3);
  });

  it('connects directly when Web Locks or BroadcastChannel are missing', () => {
    const relay = new ServerEventsRelay(environment({ BroadcastChannel: undefined }));
    relay.subscribe('person_created', vi.fn());
    expect(FakeEventSource.open).toHaveLength(1);
    expect(relay.leader).toBe(false);
  });

  it('does nothing without EventSource', () => {
    const relay = new ServerEventsRelay(environment({ EventSource: undefined }));
    expect(() => relay.subscribe('person_created', vi.fn())).not.toThrow();
    expect(FakeEventSource.instances).toHaveLength(0);
  });

  it('ignores malformed payloads and keeps other handlers running when one throws', () => {
    const relay = new ServerEventsRelay(environment());
    const error = vi.spyOn(console, 'error').mockImplementation(() => undefined);
    const good = vi.fn();
    relay.subscribe('person_created', () => {
      throw new Error('boom');
    });
    relay.subscribe('person_created', good);
    const source = FakeEventSource.open[0]!;
    source.emit('person_created', 'not json{');
    expect(good).not.toHaveBeenCalled();
    source.emit('person_created', { person_id: 1 });
    expect(good).toHaveBeenCalledOnce();
    expect(error).toHaveBeenCalled();
    error.mockRestore();
  });

  it('closes the stream on pagehide and reopens after a back/forward cache restore', () => {
    const target = new EventTarget();
    const relay = new ServerEventsRelay(environment({ target, BroadcastChannel: undefined }));
    relay.subscribe('person_created', vi.fn());
    target.dispatchEvent(new Event('pagehide'));
    expect(FakeEventSource.open).toHaveLength(0);
    const restored = Object.assign(new Event('pageshow'), { persisted: true });
    target.dispatchEvent(restored);
    expect(FakeEventSource.open).toHaveLength(1);
  });

  it('releases the lock and closes the channel when the last subscriber leaves', async () => {
    const locks = fakeLocks();
    const relay = new ServerEventsRelay(environment({ locks }));
    const off = relay.subscribe('person_created', vi.fn());
    await flush();
    off();
    off(); // idempotent
    await vi.advanceTimersByTimeAsync(2000);
    expect(relay.leader).toBe(false);
    expect(FakeEventSource.open).toHaveLength(0);
    expect(FakeChannel.all.every((c) => c.closed)).toBe(true);

    // The lock is free again: a new tab becomes leader straight away.
    const next = new ServerEventsRelay(environment({ locks }));
    next.subscribe('person_created', vi.fn());
    await flush();
    expect(next.leader).toBe(true);
  });

  it('withdraws a waiting lock request when a follower stops', async () => {
    const locks = fakeLocks();
    const leader = new ServerEventsRelay(environment({ locks }));
    const follower = new ServerEventsRelay(environment({ locks }));
    leader.subscribe('person_created', vi.fn());
    const off = follower.subscribe('person_created', vi.fn());
    await flush();
    off();
    await vi.advanceTimersByTimeAsync(2000);
    // The follower must not open its own stream after its request was aborted.
    expect(FakeEventSource.open).toHaveLength(1);
    expect(follower.leader).toBe(false);
  });
});
