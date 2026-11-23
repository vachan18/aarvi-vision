# ADR 0001: Concurrency model for Server-Sent Events

- **Status:** Accepted
- **Date:** 2026-11-21
- **Issue:** #84 ([I1] Server freezes when ~4 tabs are open)

## Context

Production runs `gunicorn --workers 1 --threads 4` (`Procfile`, `Dockerfile`, `render.yaml`). With the `gthread` worker, every request holds one thread until its response finishes. `/api/events` is a Server-Sent Events stream, so it holds a thread for as long as the stream is open.

Before #84, `base.html` loaded `events.js` on every page, and `EventBus.stream()` never ended. Four open tabs used all four threads, and every other request, including `/api/recognize`, waited until a tab was closed. For an assistive tool used by blind people, that means an outage.

We considered two ways to fix it:

1. **Switch to an async worker** (`gunicorn -k gevent`). An idle stream then costs a cheap greenlet instead of an OS thread.
2. **Stay on `gthread`** and limit how many streams there are and how long each one lasts.

## Decision

**Stay on `gthread`** and limit streams:

- **Fewer connections.** `events.js` is loaded only on pages that use live events (currently Manage). Tabs share one connection per browser: a leader tab holds a Web Lock and re-sends events to the other tabs over `BroadcastChannel`. The React app ports this as `frontend/src/services/events/serverEvents.ts` ([O3] #142) with the same lock and channel names, so classic and React tabs share one connection. It runs only while Manage or a person's profile is open.
- **Subscriber cap.** `SSE_MAX_SUBSCRIBERS` (default 2, kept below `--threads`) limits how many streams are open at once. Extra connections get `503` with `Retry-After`, and the client backs off with jitter.
- **Lifetime limit.** Each stream ends after `SSE_STREAM_MAX_SECONDS` (default 300). The browser then reconnects after the `retry:` delay, so no thread is held forever.
- **Reliable cleanup.** The subscriber is removed in the generator's `finally` and again in `Response.call_on_close`. This covers clients that disconnect before the first chunk is sent. A closed tab is noticed at the next heartbeat (`SSE_HEARTBEAT_SECONDS`, default 15).

## Why not gevent

- **The main work is CPU-bound.** `/api/recognize` runs OpenCV DNN and NumPy code, which does not yield to the gevent hub. While a frame is being processed, every greenlet in the worker would stop, including health checks and every SSE heartbeat. Today, OS threads let OpenCV run while other threads handle requests.
- **Monkey-patching risk.** gevent has to patch `socket`, `threading`, `queue` and `time` before anything else is imported. The app uses `sqlite3`, `cryptography`, a separate `websockets` server thread (`app/services/websocket_service.py`), and `threading.Lock` / `queue.Queue` in its services. Each of these needs checking under patching, and failures tend to show up only under load.
- **The problem is small.** This is a local-first, single-user tool. Live events matter on one page, and one connection per browser is enough. Limiting streams fixes the outage without changing the runtime.

## Consequences

- At most `SSE_MAX_SUBSCRIBERS` browsers or devices get live updates at the same time. Others get `503`, retry with backoff, and connect when a slot frees up. Pages still work without live events. They simply update on the next reload or user action.
- Raising `SSE_MAX_SUBSCRIBERS` needs a matching increase in `--threads`. Keep at least two threads free for normal requests.
- `scripts/sse_load_test.py` checks this behaviour against a running server.

## When to revisit

Revisit if live events are needed on many pages or by many devices at once. The preferred option then is to serve SSE from a separate async process (for example a small ASGI app behind the same proxy) and keep the inference worker on `gthread`. Moving the whole app to `-k gevent` would also require moving inference out of the worker.
