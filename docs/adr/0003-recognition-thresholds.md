# ADR 0003: Recognition thresholds chosen by measured error rates, and names confirmed over frames

- **Status:** Accepted
- **Date:** 2026-12-10
- **Issues:** epic #91 (J. Recognition accuracy and trust), #92 (multi-frame confirmation), #95 (ambiguity margin), #70 (expressions), #209 (photo replace bug)

## Context

AARVI tells a blind user who is in front of them. A wrong name is worse than no name: the user cannot look again to check it.

Until now the match threshold was 0.363, OpenCV Zoo's value for comparing **two** SFace photos, and the uncertain band started at 0.30. Live matching does something different. It scores every face against **every** enrolled person, as the better of their nearest photo and their photos' mean, and names the best one. Each enrolled person and each extra photo gives a stranger another chance to clear the threshold, so the pairwise threshold was never the right reference. Nothing measured the error rates, and each 1.2 s webcam frame was judged on its own.

## Decision

1. **One decision function.** `app/services/match_policy.classify` turns a gallery score into `recognized`, `uncertain` or `unknown`. Live recognition and the offline harness (`app/services/recognition_eval.py`, `scripts/eval/`) both call it, together with the production `GallerySnapshot.match`, so the measured rates are those of the running code.
2. **Thresholds chosen by a rule, on an open-set benchmark.** The rule is the lowest threshold whose false-acceptance rate and misidentification rate are both ≤ 0.1%, with 4 enrolment photos per person and 50 people enrolled. FRR is checked at the other sizes. On LFW that gives a **threshold of 0.51** (from 0.363) and an **uncertain lower bound of 0.40** (from 0.30). For 50 people the false-acceptance rate falls from 13.4% to 0.07%, and FRR rises from 1.1% to 1.9%.
3. **A look-alike margin of 0.05.** A face that beats the runner-up person by less than the margin is uncertain. LFW contains no look-alikes, so this could not be measured; it is kept because it cost nothing measurable, and family galleries contain siblings and twins.
4. **A face-size gate, off.** `RECOGNITION_MIN_FACE_PX` exists but defaults to 0: the benchmark's faces are all large, so its effect could not be measured.
5. **Confirmation over frames, on the server.** Live clients send one `stream_id` per session. A per-app `FaceTracker` follows faces by box overlap plus embedding agreement, and confirms a name when it fills 2 of the last 3 frames and no other person is named in them. Only confirmed names are shown, spoken and logged. At the time this ADR was accepted, a single image was confirmed from its one frame; the later server-side liveness gate supersedes that behavior and returns no identity for still images or old clients without a proof.
6. **"Disgust" is never reported** as an expression. The remaining classes keep their unboosted probabilities.

## Consequences

- Fewer false names, more "not sure" answers. With one enrolment photo, about 1 in 8 genuine sightings is not named, so the 4-pose enrolment matters.
- Galleries much larger than 50 people need a higher threshold (0.57 for 200). The README says so.
- LFW is press photography, not webcam frames, so real FRR will be higher. The harness runs the same protocol on a local consented set (`data/eval/local/`), which should be collected before a deployment is trusted.
- A confirmed name costs one extra frame, about 1.2 s.
- The tracker is in memory and per process, like the frame queue and rate limits; AARVI already runs one worker.
- #92 asked for a client-side tracker. The server owns it here, so that logging, the React page and the classic page share one rule and a client cannot skip it.

## Alternatives considered

- **Keep 0.363 and rely on voting alone.** Rejected: in the simulation, voting does not remove *repeated* false accepts (the same stranger matched on every frame), and the stranger rate at 0.363 was 4–43%.
- **Per-person thresholds** (#95). Deferred: they need an admin UI and a migration, and the global rule must be right first.
- **A client-side tracker** (#92 as written). Rejected, for the reasons in the last consequence above.
