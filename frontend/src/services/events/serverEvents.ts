/**
 * Live server events (port of app/static/js/events.js, ADR 0001).
 *
 * Each open /api/events stream holds a server worker thread, so a browser keeps
 * ONE connection for all its tabs:
 *  - Tabs elect a leader with the Web Locks API. The tab holding the
 *    'iris-sse-leader' lock opens the only EventSource. When it closes or stops
 *    listening, the lock is released and a waiting tab takes over.
 *  - The leader re-sends every event on BroadcastChannel('iris-sse').
 * The names match events.js, so classic and React tabs share one connection
 * while both interfaces exist (#138).
 *
 * The relay runs only while something subscribes (Manage and person pages),
 * and stops, releasing its lock, when the last subscriber leaves.
 */

export const SERVER_EVENT_TYPES = ['system_status', 'database_updated', 'person_created', 'alert'] as const;
export type ServerEventType = (typeof SERVER_EVENT_TYPES)[number];
export type ServerEventHandler = (payload: unknown) => void;

export const LOCK_NAME = 'iris-sse-leader';
export const CHANNEL_NAME = 'iris-sse';
const MIN_BACKOFF = 5000;
const MAX_BACKOFF = 60_000;
/** Moving between two live pages (Manage -> person) keeps the connection instead of reopening it. */
const STOP_GRACE_MS = 2000;

/** Browser APIs the relay uses; tests pass fakes. */
export interface RelayEnvironment {
  EventSource: typeof EventSource | undefined;
  BroadcastChannel: typeof BroadcastChannel | undefined;
  locks: LockManager | undefined;
  random: () => number;
  target: Pick<Window, 'addEventListener' | 'removeEventListener'>;
}

function browserEnvironment(): RelayEnvironment {
  // Older browsers and insecure origins lack navigator.locks, whatever the DOM types say.
  const locks = (navigator as { locks?: LockManager }).locks;
  return {
    EventSource: typeof EventSource === 'undefined' ? undefined : EventSource,
    BroadcastChannel: typeof BroadcastChannel === 'undefined' ? undefined : BroadcastChannel,
    locks,
    random: Math.random,
    target: window,
  };
}

function isEventType(value: unknown): value is ServerEventType {
  return typeof value === 'string' && (SERVER_EVENT_TYPES as readonly string[]).includes(value);
}

export class ServerEventsRelay {
  private readonly handlers = new Map<ServerEventType, Set<ServerEventHandler>>();
  private subscribers = 0;
  private active = false;
  private isLeader = false;
  private source: EventSource | null = null;
  private channel: BroadcastChannel | null = null;
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  private backoff = MIN_BACKOFF;
  private releaseLeadership: (() => void) | null = null;
  private lockRequest: AbortController | null = null;
  private stopTimer: ReturnType<typeof setTimeout> | null = null;

  constructor(private readonly env: RelayEnvironment = browserEnvironment()) {}

  /** Listen for one event type. Returns an unsubscribe function. */
  subscribe(type: ServerEventType, handler: ServerEventHandler): () => void {
    let set = this.handlers.get(type);
    if (!set) {
      set = new Set();
      this.handlers.set(type, set);
    }
    set.add(handler);
    this.subscribers++;
    if (this.stopTimer) {
      clearTimeout(this.stopTimer);
      this.stopTimer = null;
    } else if (this.subscribers === 1 && !this.active) {
      this.start();
    }

    let subscribed = true;
    return () => {
      if (!subscribed) return;
      subscribed = false;
      this.handlers.get(type)?.delete(handler);
      this.subscribers--;
      if (this.subscribers === 0) {
        this.stopTimer = setTimeout(() => {
          this.stopTimer = null;
          this.stop();
        }, STOP_GRACE_MS);
      }
    };
  }

  get leader(): boolean {
    return this.isLeader;
  }

  get connected(): boolean {
    return this.source !== null && this.source.readyState === 1; // EventSource.OPEN
  }

  private deliver(type: ServerEventType, payload: unknown) {
    for (const handler of [...(this.handlers.get(type) ?? [])]) {
      try {
        handler(payload);
      } catch (error) {
        console.error(error);
      }
    }
  }

  private start() {
    const { EventSource: Source, BroadcastChannel: Channel, locks, target } = this.env;
    if (!Source) return; // pages still work; they update on the next action or reload
    this.active = true;
    target.addEventListener('pagehide', this.onPageHide);
    target.addEventListener('pageshow', this.onPageShow);

    if (!Channel || !locks) {
      // No way to share: connect on our own. The server's subscriber cap still protects the worker.
      this.openSource();
      return;
    }

    this.channel = new Channel(CHANNEL_NAME);
    this.channel.onmessage = (event: MessageEvent) => {
      const message = (event.data ?? {}) as { type?: unknown; payload?: unknown };
      if (!this.isLeader && isEventType(message.type)) this.deliver(message.type, message.payload);
    };

    const request = new AbortController();
    this.lockRequest = request;
    // Waits until this tab gets the lock, then holds it until stop() resolves the promise.
    locks
      .request(LOCK_NAME, { signal: request.signal }, () => {
        if (!this.active || request.signal.aborted) return undefined;
        this.isLeader = true;
        this.openSource();
        return new Promise<void>((resolve) => {
          this.releaseLeadership = resolve;
        });
      })
      .catch(() => {
        // Aborted by stop(), or locks unavailable (e.g. an opaque origin): connect directly if still wanted.
        if (this.active && !request.signal.aborted) this.openSource();
      });
  }

  private stop() {
    this.active = false;
    this.env.target.removeEventListener('pagehide', this.onPageHide);
    this.env.target.removeEventListener('pageshow', this.onPageShow);
    this.closeSource();
    this.lockRequest?.abort();
    this.lockRequest = null;
    this.releaseLeadership?.();
    this.releaseLeadership = null;
    this.isLeader = false;
    if (this.channel) {
      this.channel.onmessage = null;
      this.channel.close();
      this.channel = null;
    }
    this.backoff = MIN_BACKOFF;
  }

  private openSource() {
    const Source = this.env.EventSource;
    if (!this.active || this.source || !Source) return;
    let source: EventSource;
    try {
      source = new Source('/api/events');
    } catch {
      this.scheduleReconnect();
      return;
    }
    this.source = source;

    source.addEventListener('connected', () => {
      this.backoff = MIN_BACKOFF;
    });
    for (const type of SERVER_EVENT_TYPES) {
      source.addEventListener(type, (event) => {
        let payload: unknown;
        try {
          payload = JSON.parse((event as MessageEvent<string>).data);
        } catch {
          return;
        }
        this.deliver(type, payload);
        this.channel?.postMessage({ type, payload });
      });
    }
    source.onerror = () => {
      // CONNECTING: the stream ended (lifetime limit) or dropped; the browser
      // reconnects by itself after the server's `retry:` delay.
      // CLOSED: the server refused (e.g. 503 at the subscriber cap): back off.
      if (this.source === source && source.readyState === 2) {
        this.source = null;
        this.scheduleReconnect();
      }
    };
  }

  private scheduleReconnect() {
    if (!this.active || this.reconnectTimer) return;
    // Exponential backoff with jitter so many clients do not retry together.
    const delay = this.backoff / 2 + this.env.random() * (this.backoff / 2);
    this.backoff = Math.min(this.backoff * 2, MAX_BACKOFF);
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null;
      this.openSource();
    }, delay);
  }

  private closeSource() {
    if (this.reconnectTimer) {
      clearTimeout(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    if (this.source) {
      this.source.onerror = null;
      this.source.close();
      this.source = null;
    }
  }

  private readonly onPageHide = () => {
    this.closeSource();
  };

  // Back from the back/forward cache: reconnect if this tab leads (or cannot share).
  private readonly onPageShow = (event: Event) => {
    if ((event as PageTransitionEvent).persisted && this.active && (this.isLeader || !this.channel)) {
      this.openSource();
    }
  };
}

let relay: ServerEventsRelay | null = null;

export function getServerEvents(): ServerEventsRelay {
  relay ??= new ServerEventsRelay();
  return relay;
}

export function setServerEventsForTests(instance: ServerEventsRelay | null): void {
  relay = instance;
}
