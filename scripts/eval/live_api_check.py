"""End-to-end check of a running AARVI server through its HTTP API.

Drives the real app the way the browser does: passcode sign-in, registration with
consent, people management, single-image and live-stream recognition, history,
analytics, deletion and consent withdrawal. Real faces come from the public LFW
benchmark photos that ``scripts/eval/fetch_lfw.py`` downloads into ``data/eval/lfw``.

Run it against a throwaway data folder, never your real one: it registers and
deletes people. For example::

    DATA_DIR=/tmp/aarvi-check ADMIN_PASSCODE=demo-pass-2468 python run.py
    python scripts/eval/live_api_check.py --base-url http://127.0.0.1:5000 \\
        --passcode demo-pass-2468 --lfw data/eval/lfw --out /tmp/aarvi-check.json

Then restart the server on the same DATA_DIR and run again with ``--phase persist``
to check that people, history and recognition survive a restart.

Each check prints PASS or FAIL; the exit code is 1 if any check failed. Only the
standard library, OpenCV and NumPy are used.
"""
from __future__ import annotations

import argparse
import base64
import http.cookiejar
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np


@dataclass
class Reply:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict[str, Any]:
        try:
            return json.loads(self.body.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            return {}


class Client:
    """A cookie-keeping HTTP client that sends the same-origin header the API's CSRF check expects."""

    def __init__(self, base_url: str) -> None:
        self.base = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(self, method: str, path: str, body: Any = None, params: dict | None = None,
             origin: str | None = None) -> Reply:
        url = self.base + path + ("?" + urllib.parse.urlencode(params) if params else "")
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        if method != "GET":
            req.add_header("Origin", origin or self.base)
        try:
            with self.opener.open(req, timeout=60) as resp:
                return Reply(resp.status, dict(resp.headers), resp.read())
        except urllib.error.HTTPError as err:
            return Reply(err.code, dict(err.headers), err.read())

    def recognize(self, img: np.ndarray, stream_id: str | None = None) -> Reply:
        body: dict[str, Any] = {"image": data_url(img)}
        if stream_id:
            body["stream_id"] = stream_id
        reply = self.call("POST", "/api/recognize", body)
        for _ in range(20):  # the API allows 10 recognitions per second per client
            if reply.status != 429:
                break
            time.sleep(0.3)
            reply = self.call("POST", "/api/recognize", body)
        return reply


def data_url(img: np.ndarray) -> str:
    ok, enc = cv2.imencode(".jpg", img)
    if not ok:
        raise ValueError("could not encode image")
    return "data:image/jpeg;base64," + base64.b64encode(enc.tobytes()).decode("ascii")


def file_data_url(path: str) -> str:
    with open(path, "rb") as fh:
        return "data:image/jpeg;base64," + base64.b64encode(fh.read()).decode("ascii")


def main_face(result: dict) -> dict | None:
    """The face nearest the centre of a 250x250 LFW photo (LFW centres its subject)."""
    faces = result.get("faces") or []
    if not faces:
        return None

    def distance(face: dict) -> float:
        box = face["box"]
        return abs(box["x"] + box["width"] / 2 - 125) + abs(box["y"] + box["height"] / 2 - 125)

    return min(faces, key=distance)


def largest_face(result: dict) -> dict | None:
    faces = result.get("faces") or []
    return max(faces, key=lambda f: f["box"]["width"]) if faces else None


class Checks:
    def __init__(self) -> None:
        self.results: list[dict[str, Any]] = []

    def __call__(self, area: str, name: str, ok: Any, detail: Any = "") -> None:
        self.results.append({"area": area, "check": name, "ok": bool(ok), "detail": str(detail)[:300]})
        suffix = f" - {str(detail)[:160]}" if detail != "" else ""
        print(f"{'PASS' if ok else 'FAIL'} [{area}] {name}{suffix}")

    @property
    def failed(self) -> int:
        return sum(not r["ok"] for r in self.results)


# ---------------------------------------------------------------------------- image conditions

def gamma(img: np.ndarray, g: float) -> np.ndarray:
    lut = np.array([((i / 255.0) ** g) * 255 for i in range(256)], np.uint8)
    return cv2.LUT(img, lut)


def rotate(img: np.ndarray, degrees: float) -> np.ndarray:
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), degrees, 1.0)
    return cv2.warpAffine(img, m, (w, h), borderMode=cv2.BORDER_REPLICATE)


def farther(img: np.ndarray, scale: float) -> np.ndarray:
    """Shrink the photo onto a canvas twice its size: the face as if seen from farther away."""
    h, w = img.shape[:2]
    small = cv2.resize(img, (int(w * scale), int(h * scale)), interpolation=cv2.INTER_AREA)
    canvas = np.full((h * 2, w * 2, 3), 127, np.uint8)
    y, x = (canvas.shape[0] - small.shape[0]) // 2, (canvas.shape[1] - small.shape[1]) // 2
    canvas[y:y + small.shape[0], x:x + small.shape[1]] = small
    return canvas


CONDITIONS = {
    "dim (gamma 2.2)": lambda im: gamma(im, 2.2),
    "very dark (gamma 4)": lambda im: gamma(im, 4.0),
    "bright (gamma 0.5)": lambda im: gamma(im, 0.5),
    "low contrast": lambda im: cv2.convertScaleAbs(im, alpha=0.4, beta=80),
    "tilt +15 deg": lambda im: rotate(im, 15),
    "tilt -15 deg": lambda im: rotate(im, -15),
    "tilt +30 deg": lambda im: rotate(im, 30),
    "mirrored": lambda im: cv2.flip(im, 1),
    "farther (face about 50% size)": lambda im: farther(im, 0.5),
    "far (face about 25% size)": lambda im: farther(im, 0.25),
    "blur (7 px Gaussian)": lambda im: cv2.GaussianBlur(im, (7, 7), 0),
}


# ---------------------------------------------------------------------------- phases

def run_persist(client: Client, passcode: str, state: dict, check: Checks) -> dict:
    r = client.call("GET", "/api/persons")
    check("persistence", "people list needs sign-in after restart", r.status in (401, 403), r.status)
    r = client.call("POST", "/api/auth/login", {"passcode": passcode})
    check("persistence", "sign in after restart", r.status == 200, r.status)
    names = sorted(p["name"] for p in client.call("GET", "/api/persons").json().get("persons", []))
    check("persistence", "registered people survive the restart", names == sorted(state["remaining"]), names)
    total = client.call("GET", "/api/history").json().get("total", 0)
    check("persistence", "history survives the restart", total >= 1, total)
    face = main_face(client.recognize(cv2.imread(state["probe_path"])).json())
    check("persistence", "recognition still works after the restart",
          face is not None and face["status"] == "recognized" and face["name"] == state["probe_name"],
          face and (face["status"], face["name"]))
    return {}


def run_full(client: Client, passcode: str, lfw: str, check: Checks, state_path: str) -> dict:
    rng = random.Random(7)

    # Startup and routes
    r = client.call("GET", "/api/health")
    check("startup", "GET /api/health", r.status == 200 and r.json().get("status") == "ok", r.status)
    r = client.call("GET", "/api/health/ready")
    check("startup", "GET /api/health/ready (models and database ready)", r.status == 200, r.body[:120])
    for path in ["/app/", "/app/live", "/app/manage", "/app/register", "/app/history", "/app/analytics",
                 "/app/accessibility", "/app/privacy", "/app/diagnostics", "/app/person/1", "/app/no-such-page"]:
        r = client.call("GET", path)
        check("routes", f"GET {path} serves the app", r.status == 200 and b'id="root"' in r.body, r.status)

    # Sign-in
    r = client.call("GET", "/api/auth/status")
    check("auth", "passcode protection is on", r.json().get("admin_protection_enabled") is True, r.json())
    r = client.call("GET", "/api/persons")
    check("auth", "people list refused before sign-in", r.status in (401, 403), r.status)
    r = client.call("POST", "/api/auth/login", {"passcode": passcode + "-wrong"})
    check("auth", "wrong passcode refused", r.status == 401, r.status)
    r = client.call("POST", "/api/auth/login", {"passcode": passcode}, origin="http://evil.example")
    check("auth", "cross-site sign-in refused", r.status == 403, r.status)
    r = client.call("POST", "/api/auth/login", {"passcode": passcode})
    check("auth", "correct passcode signs in", r.status == 200, r.status)

    # Input validation
    blank = np.full((240, 320, 3), 200, np.uint8)
    r = client.call("POST", "/api/recognize", {"image": "not-base64!!"})
    check("validation", "invalid base64 refused (400)", r.status == 400, r.status)
    r = client.call("POST", "/api/recognize", {"image": base64.b64encode(b"hello").decode()})
    check("validation", "bytes that are not an image refused (400)", r.status == 400, r.status)
    r = client.call("POST", "/api/recognize", {})
    check("validation", "missing image refused (400)", r.status == 400, r.status)
    r = client.recognize(blank)
    check("validation", "image without a face: 0 faces", r.status == 200 and r.json().get("faces_count") == 0,
          r.json().get("message"))
    r = client.call("POST", "/api/recognize", {"image": data_url(blank), "stream_id": "x"})
    check("validation", "malformed stream_id refused (400)", r.status == 400, r.status)

    # Pick 5 people with at least 4 single-face photos to enrol (LFW photos can show bystanders,
    # and registration rightly refuses a photo with two faces).
    people = []
    for name in sorted(os.listdir(lfw)):
        files = sorted(os.listdir(os.path.join(lfw, name)))
        if len(files) >= 12:
            people.append((name, [os.path.join(lfw, name, f) for f in files]))
    enrolled: list[tuple[str, list[str]]] = []
    for name, files in people:
        single = [p for p in files[:10] if client.recognize(cv2.imread(p)).json().get("faces_count") == 1]
        if len(single) >= 4:
            enrolled.append((name.replace("_", " "), single[:4] + [p for p in files if p not in single[:4]]))
        if len(enrolled) == 5:
            break

    # Registration rules
    first_name, first_files = enrolled[0]
    three = [file_data_url(p) for p in first_files[:3]]
    r = client.call("POST", "/api/persons", {"name": first_name, "images": three})
    check("register", "registration without consent refused", r.status == 400, r.json().get("error"))
    r = client.call("POST", "/api/persons", {"name": "", "consent": True, "images": three[:1]})
    check("register", "empty name refused", r.status == 400, r.json().get("error"))
    r = client.call("POST", "/api/persons", {"name": "No Photo", "consent": True})
    check("register", "registration without a photo refused", r.status == 400, r.json().get("error"))
    r = client.call("POST", "/api/persons", {"name": "Blank Photo", "consent": True, "images": [data_url(blank)]})
    check("register", "photo without a face refused", r.status == 400, r.json().get("error"))

    ids: dict[str, int] = {}
    for name, files in enrolled:
        r = client.call("POST", "/api/persons",
                        {"name": name, "consent": True, "images": [file_data_url(p) for p in files[:3]]})
        check("register", f"register {name}: 3 photos with consent", r.status == 201, r.status)
        if r.status == 201:
            ids[name] = r.json()["person"]["id"]
    if len(ids) < 5:
        return {}

    # Management
    pid = ids[first_name]
    r = client.call("GET", "/api/persons")
    check("manage", "people list shows 5 people", r.json().get("count") == 5, r.json().get("count"))
    r = client.call("GET", "/api/persons", params={"q": first_name.split()[0]})
    check("manage", "search by name", any(p["name"] == first_name for p in r.json().get("persons", [])),
          r.json().get("count"))
    check("manage", "profile has 3 photos",
          len(client.call("GET", f"/api/persons/{pid}/images").json().get("images", [])) == 3)
    r = client.call("GET", f"/api/persons/{pid}/consent")
    check("consent", "consent record stored", r.status == 200 and r.json().get("consent"), r.status)
    r = client.call("PUT", f"/api/persons/{pid}", {"name": first_name + " Renamed"})
    check("manage", "rename", r.status == 200, r.status)
    client.call("PUT", f"/api/persons/{pid}", {"name": first_name})
    r = client.call("POST", f"/api/persons/{pid}/images", {"image": file_data_url(first_files[3])})
    check("manage", "add a fourth photo", r.status in (200, 201), r.status)
    r = client.call("GET", "/api/persons/99999")
    check("manage", "unknown person id gives 404", r.status == 404, r.status)

    # Known people: their photos that were not enrolled
    known = {"photos": 0, "correct": 0, "wrong_person": 0, "uncertain": 0, "unknown": 0, "no_face": 0}
    for name, files in enrolled:
        start = 4 if name == first_name else 3
        for path in files[start:start + 8]:
            known["photos"] += 1
            face = main_face(client.recognize(cv2.imread(path)).json())
            if face is None:
                known["no_face"] += 1
            elif face["status"] == "recognized":
                known["correct" if face["person_id"] == ids[name] else "wrong_person"] += 1
            else:
                known[face["status"]] += 1
    check("recognition", "registered people: never named as someone else", known["wrong_person"] == 0, known)
    check("recognition", "registered people: most photos named correctly",
          known["correct"] >= 0.6 * known["photos"], known)

    # Strangers: people who were never registered
    enrolled_dirs = {n.replace(" ", "_") for n, _ in enrolled}
    strangers = rng.sample([d for d in sorted(os.listdir(lfw)) if d not in enrolled_dirs], 80)
    unseen = {"photos": 0, "named": 0, "unknown": 0, "uncertain": 0, "no_face": 0}
    named_without_confirmation = 0
    for d in strangers:
        path = os.path.join(lfw, d, sorted(os.listdir(os.path.join(lfw, d)))[0])
        result = client.recognize(cv2.imread(path)).json()
        face = main_face(result)
        unseen["photos"] += 1
        if face is None:
            unseen["no_face"] += 1
        else:
            unseen["named" if face["status"] == "recognized" else face["status"]] += 1
        named_without_confirmation += sum(
            1 for f in result.get("faces", [])
            if f["status"] != "recognized" and (f.get("confirmation") or {}).get("name"))
    check("recognition", "80 strangers: none named as a registered person", unseen["named"] == 0, unseen)
    check("recognition", "an unknown or uncertain face never carries a name", named_without_confirmation == 0)

    # Several faces in one frame
    def first_photo(d: str) -> str:
        return os.path.join(lfw, d, sorted(os.listdir(os.path.join(lfw, d)))[0])

    b_name, b_files = enrolled[1]
    c_name, c_files = enrolled[2]
    composite = np.hstack([cv2.imread(b_files[3]), cv2.imread(first_photo(strangers[0])), cv2.imread(c_files[3])])
    faces = client.recognize(composite).json().get("faces", [])
    thirds = [[f for f in faces if lo <= f["box"]["x"] < hi] for lo, hi in ((0, 250), (250, 500), (500, 750))]
    check("multi-face", "three people side by side: at least 3 faces found", len(faces) >= 3,
          [(f["status"], f["name"]) for f in faces])
    check("multi-face", "left: registered person named", any(f["person_id"] == ids[b_name] for f in thirds[0]))
    check("multi-face", "middle: stranger not named",
          thirds[1] and all(f["status"] != "recognized" for f in thirds[1]))
    check("multi-face", "right: registered person named", any(f["person_id"] == ids[c_name] for f in thirds[2]))

    # Lighting, angle and distance (synthetic changes to one real photo)
    probe = cv2.imread(b_files[3])
    conditions = {}
    for label, change in CONDITIONS.items():
        face = largest_face(client.recognize(change(probe)).json())
        conditions[label] = None if face is None else {
            "status": face["status"], "name": face["name"], "similarity": face["similarity"]}
        wrong = face is not None and face["status"] == "recognized" and face["person_id"] != ids[b_name]
        check("conditions", f"{label}: never the wrong name", not wrong, conditions[label])

    # Multi-frame confirmation on a live stream
    stream = f"check{int(time.time())}"
    frames = []
    for _ in range(4):
        conf = main_face(client.recognize(probe, stream_id=stream).json())["confirmation"]
        frames.append({k: conf[k] for k in ("state", "name", "frames_agreeing", "frames_required")})
    check("multi-frame", "first frame of a live stream is not confirmed yet", frames[0]["state"] != "confirmed",
          frames[0])
    confirmed_at = next((i + 1 for i, f in enumerate(frames) if f["state"] == "confirmed"), None)
    check("multi-frame", "name confirmed once enough frames agree",
          confirmed_at == frames[0]["frames_required"] and frames[confirmed_at - 1]["name"] == b_name, frames)
    stranger_stream = f"stranger{int(time.time())}"
    stranger_img = cv2.imread(first_photo(strangers[1]))
    confs = [main_face(client.recognize(stranger_img, stream_id=stranger_stream).json())["confirmation"]
             for _ in range(5)]
    check("multi-frame", "stranger on 5 frames: never confirmed or named",
          all(c["state"] != "confirmed" and not c["name"] for c in confs), confs[-1])

    # History and analytics
    history = client.call("GET", "/api/history", params={"limit": 200}).json()
    check("history", "history has entries", history.get("total", 0) > 0, history.get("total"))
    logged = {entry.get("person_name") for entry in history.get("logs", [])}
    check("history", "no stranger is ever logged by name",
          not any(n and n.replace(" ", "_") in strangers for n in logged), sorted(n for n in logged if n))
    r = client.call("GET", "/api/history", params={"person_id": pid})
    check("history", "filter by person", r.status == 200, r.json().get("total"))
    check("history", "statistics", client.call("GET", "/api/history/stats").status == 200)
    r = client.call("GET", "/api/history/export")
    content_type = {k.lower(): v for k, v in r.headers.items()}.get("content-type", "")
    check("history", "CSV export", r.status == 200 and content_type == "text/csv; charset=utf-8", content_type)
    if history.get("logs"):
        log_id = history["logs"][0]["id"]
        check("history", "delete one entry", client.call("DELETE", f"/api/history/{log_id}").status == 200)
        check("history", "deleted entry is gone", client.call("GET", f"/api/history/{log_id}").status == 404)
    for name in ("metrics", "expressions", "latency", "presence"):
        check("analytics", f"GET /api/analytics/{name}", client.call("GET", f"/api/analytics/{name}").status == 200)
    check("analytics", "unknown-visitor suggestions", client.call("GET", "/api/suggestions/unknown").status == 200)
    check("system", "diagnostics", client.call("GET", "/api/diagnostics").status == 200)
    check("system", "backup export", client.call("GET", "/api/database/export").status == 200)

    # Deletion and consent withdrawal
    del_name, del_files = enrolled[4]
    check("delete", "delete a person", client.call("DELETE", f"/api/persons/{ids[del_name]}").status == 200)
    check("delete", "deleted person gives 404", client.call("GET", f"/api/persons/{ids[del_name]}").status == 404)
    face = main_face(client.recognize(cv2.imread(del_files[3])).json())
    check("delete", "deleted person is no longer named", face is None or face["status"] != "recognized",
          face and (face["status"], face["name"]))
    wd_name, wd_files = enrolled[3]
    r = client.call("POST", f"/api/persons/{ids[wd_name]}/consent/withdraw", {})
    check("consent", "withdraw consent erases the person", r.status == 200, r.status)
    face = main_face(client.recognize(cv2.imread(wd_files[3])).json())
    check("consent", "person who withdrew is no longer named", face is None or face["status"] != "recognized",
          face and (face["status"], face["name"]))

    # Sign-out
    check("auth", "sign out", client.call("POST", "/api/auth/logout").status == 200)
    r = client.call("GET", "/api/persons")
    check("auth", "after sign-out, people list refused", r.status in (401, 403), r.status)

    with open(state_path, "w", encoding="utf-8") as fh:
        json.dump({"remaining": [n for n, _ in enrolled[:3]], "probe_path": b_files[4], "probe_name": b_name}, fh)
    return {"registered_people": known, "strangers": unseen, "conditions": conditions, "live_stream": frames}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--base-url", default="http://127.0.0.1:5000")
    parser.add_argument("--passcode", default=os.environ.get("AARVI_PASSCODE", ""),
                        help="the server's ADMIN_PASSCODE (or set AARVI_PASSCODE)")
    parser.add_argument("--lfw", default=os.path.join("data", "eval", "lfw"))
    parser.add_argument("--out", required=True, help="where to write the JSON report")
    parser.add_argument("--phase", choices=("full", "persist"), default="full")
    parser.add_argument("--state", help="state file shared by the two phases (default: <out>.state.json)")
    args = parser.parse_args()
    if not args.passcode:
        parser.error("--passcode is required: start the server with ADMIN_PASSCODE set")

    state_path = args.state or args.out + ".state.json"
    client = Client(args.base_url)
    check = Checks()
    if args.phase == "persist":
        with open(state_path, encoding="utf-8") as fh:
            summary = run_persist(client, args.passcode, json.load(fh), check)
    else:
        if not os.path.isdir(args.lfw):
            parser.error(f"{args.lfw} not found: run scripts/eval/fetch_lfw.py first")
        summary = run_full(client, args.passcode, args.lfw, check, state_path)

    with open(args.out, "w", encoding="utf-8") as fh:
        json.dump({"checks": check.results, "summary": summary}, fh, indent=1)
    if summary:
        print("SUMMARY", json.dumps(summary))
    print(f"TOTAL {len(check.results) - check.failed}/{len(check.results)} passed")
    return 1 if check.failed else 0


if __name__ == "__main__":
    sys.exit(main())
