"""Load test for SSE thread starvation ([I1] Issue #84).

Opens many /api/events streams (like many open tabs or devices), then checks
that /api/health and /api/recognize still answer quickly.

Start the server with the production command first, for example:

    gunicorn --bind 0.0.0.0:5000 --workers 1 --threads 4 run:app

then run:

    python scripts/sse_load_test.py --base-url http://127.0.0.1:5000 --sse-clients 10

Exits with status 1 if the /api/health p95 latency is 200 ms or more, if any
single request takes 1 s or more (a stall behind held threads), or if a health
check fails. Uses only the standard library.
"""
import argparse
import base64
import http.client
import json
import statistics
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

SAMPLE_IMAGE = Path(__file__).resolve().parent.parent / "tests" / "data" / "sample_face.jpg"
HEALTH_P95_LIMIT_S = 0.200
# Any single request this slow means requests were queued behind held threads.
STALL_LIMIT_S = 1.0


def _connection(base, timeout):
    cls = http.client.HTTPSConnection if base.scheme == "https" else http.client.HTTPConnection
    return cls(base.hostname, base.port, timeout=timeout)


def hold_sse_stream(base, stop, results, lock):
    """Open one SSE stream and keep reading it until `stop` is set."""
    conn = _connection(base, timeout=5)
    try:
        conn.request("GET", "/api/events", headers={"Accept": "text/event-stream"})
        sock = conn.sock  # http.client may drop conn.sock once the response owns it
        resp = conn.getresponse()
        with lock:
            results.append(resp.status)
        if resp.status != 200:
            resp.read()
            return
        # Block on reads with no timeout: after a socket timeout Python refuses
        # further reads, which would turn this loop into a busy spin. The
        # thread is a daemon, so it ends with the script.
        sock.settimeout(None)
        while not stop.is_set():
            if not resp.fp.readline():
                break  # server ended the stream (lifetime limit)
    except OSError as exc:
        with lock:
            results.append(f"error: {exc}")
    finally:
        conn.close()


def timed_request(base, method, path, body=None, headers=None):
    conn = _connection(base, timeout=30)
    start = time.perf_counter()
    try:
        conn.request(method, path, body=body, headers=headers or {})
        resp = conn.getresponse()
        resp.read()
        return resp.status, time.perf_counter() - start
    finally:
        conn.close()


def percentile(values, pct):
    if not values:
        return float("nan")
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round(pct / 100 * (len(ordered) - 1))))
    return ordered[index]


def summarize(name, samples):
    latencies = [t for status, t in samples if status == 200]
    failures = [status for status, _ in samples if status != 200]
    if latencies:
        print(
            f"{name:<16} n={len(samples):<4} ok={len(latencies):<4} "
            f"p50={statistics.median(latencies) * 1000:7.1f} ms  "
            f"p95={percentile(latencies, 95) * 1000:7.1f} ms  "
            f"max={max(latencies) * 1000:7.1f} ms"
        )
    else:
        print(f"{name:<16} n={len(samples):<4} ok=0")
    if failures:
        print(f"{'':<16} non-200 statuses: {sorted(set(failures))}")
    return latencies, failures


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    parser.add_argument("--sse-clients", type=int, default=10)
    parser.add_argument("--duration", type=float, default=20.0, help="seconds to run the request loop")
    parser.add_argument("--no-recognize", action="store_true", help="skip /api/recognize calls")
    args = parser.parse_args()

    base = urlsplit(args.base_url)
    stop = threading.Event()
    lock = threading.Lock()
    sse_results = []

    print(f"Opening {args.sse_clients} SSE streams to {args.base_url}/api/events ...")
    sse_threads = [
        threading.Thread(target=hold_sse_stream, args=(base, stop, sse_results, lock), daemon=True)
        for _ in range(args.sse_clients)
    ]
    for t in sse_threads:
        t.start()
    time.sleep(2.0)  # let the streams connect

    with lock:
        accepted = sse_results.count(200)
        rejected = sse_results.count(503)
        other = [r for r in sse_results if r not in (200, 503)]
    print(f"SSE streams: {accepted} accepted, {rejected} rejected with 503, {len(other)} other {other or ''}")

    recognize_body = None
    if not args.no_recognize and SAMPLE_IMAGE.exists():
        encoded = base64.b64encode(SAMPLE_IMAGE.read_bytes()).decode("ascii")
        recognize_body = json.dumps({"image": f"data:image/jpeg;base64,{encoded}"})

    health, recognize = [], []
    end = time.monotonic() + args.duration
    next_recognize = 0.0
    while time.monotonic() < end:
        try:
            health.append(timed_request(base, "GET", "/api/health"))
        except OSError as exc:
            health.append((f"error: {exc}", 0.0))
        # /api/recognize is rate limited per client; stay at about 1 call/s.
        if recognize_body and time.monotonic() >= next_recognize:
            next_recognize = time.monotonic() + 1.1
            try:
                recognize.append(
                    timed_request(base, "POST", "/api/recognize", recognize_body, {"Content-Type": "application/json"})
                )
            except OSError as exc:
                recognize.append((f"error: {exc}", 0.0))
        time.sleep(0.1)

    stop.set()
    print()
    health_ok, health_failures = summarize("/api/health", health)
    if recognize_body:
        summarize("/api/recognize", recognize)

    p95 = percentile(health_ok, 95)
    slowest = max([t for _, t in health + recognize] or [0.0])
    passed = (
        bool(health_ok)
        and not health_failures
        and p95 < HEALTH_P95_LIMIT_S
        and slowest < STALL_LIMIT_S
    )
    print()
    if passed:
        print("PASS")
    else:
        print(
            f"FAIL: /api/health p95 must be < {HEALTH_P95_LIMIT_S * 1000:.0f} ms, no request may take "
            f">= {STALL_LIMIT_S:.0f} s, and every health check must succeed "
            f"(p95={p95 * 1000:.1f} ms, slowest={slowest * 1000:.1f} ms)"
        )
    return 0 if passed else 1


if __name__ == "__main__":
    sys.exit(main())
