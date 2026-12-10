"""Multi-frame confirmation of identities on live streams ([J1] #92).

Each webcam frame is matched on its own, so one unlucky frame used to put a
wrong name on screen, into the history and into the user's ear. A blind user
cannot look again to check it. This tracker follows each face across the
frames of one live stream and confirms a name only when it is stable:

* **Association.** A face joins an existing track when the boxes overlap
  (IoU >= ``assoc_iou``) and the embeddings agree (cosine to the track's
  running mean >= ``assoc_cosine``). Two people crossing paths overlap but do
  not agree, so they keep their own tracks.
* **Vote.** A track keeps the per-frame decisions of its last ``window`` frames
  (a person id when ``match_policy`` said ``recognized``, otherwise None). A
  person is confirmed once they fill ``frames_required`` of those frames and
  no other person appears in them. See :func:`vote`.

Only embeddings and boxes are held, in memory, never frames or crops (#145).
Tracks expire after ``ttl_seconds`` without a sighting. The number of tracks
per stream and of streams is capped, the least recently used going first, so a
client cannot grow it without bound. Frame workers call :meth:`update` from
several threads, so all state is behind one lock.
"""
from __future__ import annotations

import threading
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, Hashable, List, Optional, Sequence

import numpy as np

CONFIRMED = "confirmed"
PENDING = "pending"
NONE = "none"


def vote(decisions: Sequence[Optional[int]], frames_required: int) -> Optional[int]:
    """The confirmed person id for a window of per-frame decisions, or None.

    A person is confirmed when they are named in at least ``frames_required``
    frames and no other person is named in the window. Frames with no name
    (unknown, uncertain, no embedding) neither help nor block.
    """
    named = [d for d in decisions if d is not None]
    if len(named) < frames_required or len(set(named)) != 1:
        return None
    return named[0]


def majority_label(labels: Sequence[Optional[str]], min_count: int) -> Optional[str]:
    """The most frequent non-empty label if it occurs at least ``min_count`` times."""
    counts = Counter(label for label in labels if label)
    if not counts:
        return None
    label, count = counts.most_common(1)[0]
    return label if count >= min_count else None


def _iou(a: Dict[str, float], b: Dict[str, float]) -> float:
    ax2, ay2 = a["x"] + a["width"], a["y"] + a["height"]
    bx2, by2 = b["x"] + b["width"], b["y"] + b["height"]
    iw = max(0.0, min(ax2, bx2) - max(a["x"], b["x"]))
    ih = max(0.0, min(ay2, by2) - max(a["y"], b["y"]))
    inter = iw * ih
    union = a["width"] * a["height"] + b["width"] * b["height"] - inter
    return inter / union if union > 0 else 0.0


def _unit(vector: Optional[np.ndarray]) -> Optional[np.ndarray]:
    if vector is None:
        return None
    flat = np.asarray(vector, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(flat))
    return flat / norm if norm > 1e-6 else None


@dataclass
class TrackInput:
    """One face of one frame, after per-frame matching."""

    box: Dict[str, float]
    embedding: Optional[np.ndarray]
    person_id: Optional[int]  # set only when the frame's decision is "recognized"
    expression: Optional[str] = None  # set only when the expression was classified


@dataclass(frozen=True)
class TrackResult:
    """The stable view of one face after this frame."""

    track_id: str
    state: str  # confirmed | pending | none
    person_id: Optional[int]  # the confirmed person, only when state == confirmed
    frames_agreeing: int
    frames_required: int
    expression: Optional[str]  # majority over the window, or None


@dataclass
class _Track:
    track_id: str
    box: Dict[str, float]
    embedding: Optional[np.ndarray]
    decisions: Deque[Optional[int]]
    expressions: Deque[Optional[str]]
    last_seen: float


@dataclass
class _Stream:
    tracks: List[_Track] = field(default_factory=list)
    next_id: int = 1


class FaceTracker:
    """Per-stream face tracks with N-of-M identity confirmation."""

    def __init__(
        self,
        *,
        frames_required: int = 2,
        window: int = 3,
        ttl_seconds: float = 5.0,
        assoc_iou: float = 0.3,
        assoc_cosine: float = 0.35,
        max_tracks_per_stream: int = 16,
        max_streams: int = 256,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not 1 <= frames_required <= window:
            raise ValueError("Need 1 <= frames_required <= window.")
        self.frames_required = frames_required
        self.window = window
        self.ttl_seconds = ttl_seconds
        self.assoc_iou = assoc_iou
        self.assoc_cosine = assoc_cosine
        self.max_tracks_per_stream = max_tracks_per_stream
        self.max_streams = max_streams
        self._clock = clock
        self._streams: "OrderedDict[Hashable, _Stream]" = OrderedDict()
        self._lock = threading.Lock()

    def update(self, stream_key: Hashable, faces: Sequence[TrackInput]) -> List[TrackResult]:
        """Add one frame's faces to the stream and return one result per face, in order."""
        now = self._clock()
        with self._lock:
            stream = self._stream(stream_key)
            stream.tracks = [t for t in stream.tracks if now - t.last_seen <= self.ttl_seconds]
            assigned = self._associate(stream.tracks, faces)
            results: List[TrackResult] = []
            for index, face in enumerate(faces):
                track = assigned.get(index)
                if track is None:
                    track = self._new_track(stream, face, now)
                else:
                    self._extend(track, face, now)
                results.append(self._result(track))
            if len(stream.tracks) > self.max_tracks_per_stream:
                stream.tracks.sort(key=lambda t: t.last_seen, reverse=True)
                del stream.tracks[self.max_tracks_per_stream:]
            return results

    def clear(self) -> None:
        with self._lock:
            self._streams.clear()

    def stream_count(self) -> int:
        with self._lock:
            return len(self._streams)

    def _stream(self, key: Hashable) -> _Stream:
        stream = self._streams.get(key)
        if stream is None:
            stream = self._streams[key] = _Stream()
            while len(self._streams) > self.max_streams:
                self._streams.popitem(last=False)
        else:
            self._streams.move_to_end(key)
        return stream

    def _associate(self, tracks: List[_Track], faces: Sequence[TrackInput]) -> Dict[int, _Track]:
        """Greedy one-to-one matching, best IoU first, among pairs that pass both gates."""
        candidates = []
        for f_index, face in enumerate(faces):
            emb = _unit(face.embedding)
            for track in tracks:
                overlap = _iou(face.box, track.box)
                if overlap < self.assoc_iou:
                    continue
                if emb is not None and track.embedding is not None:
                    if float(emb @ track.embedding) < self.assoc_cosine:
                        continue
                candidates.append((overlap, f_index, track))
        candidates.sort(key=lambda c: c[0], reverse=True)
        assigned: Dict[int, _Track] = {}
        used = set()
        for _, f_index, track in candidates:
            if f_index in assigned or id(track) in used:
                continue
            assigned[f_index] = track
            used.add(id(track))
        return assigned

    def _new_track(self, stream: _Stream, face: TrackInput, now: float) -> _Track:
        track = _Track(
            track_id=f"t{stream.next_id}",
            box=dict(face.box),
            embedding=_unit(face.embedding),
            decisions=deque([face.person_id], maxlen=self.window),
            expressions=deque([face.expression], maxlen=self.window),
            last_seen=now,
        )
        stream.next_id += 1
        stream.tracks.append(track)
        return track

    def _extend(self, track: _Track, face: TrackInput, now: float) -> None:
        track.box = dict(face.box)
        emb = _unit(face.embedding)
        if emb is not None:
            # Running mean, renormalised: follows slow pose changes, resists one bad frame.
            track.embedding = emb if track.embedding is None else _unit(track.embedding + emb)
        track.decisions.append(face.person_id)
        track.expressions.append(face.expression)
        track.last_seen = now

    def _result(self, track: _Track) -> TrackResult:
        confirmed = vote(track.decisions, self.frames_required)
        named = [d for d in track.decisions if d is not None]
        if confirmed is not None:
            state, agreeing = CONFIRMED, len(named)
        elif named:
            state, agreeing = PENDING, Counter(named).most_common(1)[0][1]
        else:
            state, agreeing = NONE, 0
        return TrackResult(
            track_id=track.track_id,
            state=state,
            person_id=confirmed,
            frames_agreeing=agreeing,
            frames_required=self.frames_required,
            expression=majority_label(track.expressions, self.frames_required),
        )


_tracker_lock = threading.Lock()


def get_face_tracker() -> FaceTracker:
    """The current app's tracker, built from its config on first use.

    Kept in ``app.extensions`` so each app (and each test app) has its own
    tracks and settings.
    """
    from flask import current_app

    tracker = current_app.extensions.get("face_tracker")
    if tracker is None:
        with _tracker_lock:
            tracker = current_app.extensions.get("face_tracker")
            if tracker is None:
                config = current_app.config
                tracker = FaceTracker(
                    frames_required=int(config.get("RECOGNITION_CONFIRM_FRAMES", 2)),
                    window=int(config.get("RECOGNITION_CONFIRM_WINDOW", 3)),
                    ttl_seconds=float(config.get("RECOGNITION_TRACK_TTL_SECONDS", 5.0)),
                    assoc_cosine=float(config.get("RECOGNITION_TRACK_COSINE", 0.35)),
                )
                current_app.extensions["face_tracker"] = tracker
    return tracker
