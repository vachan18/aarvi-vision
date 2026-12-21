// Measure on-device blink counting against hand-labelled clips.
//
//     node scripts/eval/evaluate_blink.mjs [--data data/eval/blink]
//
// Layout: data/eval/blink/<clip>.trace.json from scripts/eval/blink_capture.html,
// and data/eval/blink/<clip>.labels.json, a JSON array of the times (ms of video
// time) at which the eyes were fully closed for each blink. One person per clip;
// only clips of people who agreed to it. data/ is git-ignored: never commit it.
//
// Replays every trace through the production BlinkTracker and face tracking
// (app/static/js/eye_blink_core.js), as the worker does, at the clip's own frame
// rate and subsampled to 20, 15 and 10 fps (slower devices), over a grid of
// close/open thresholds. A detection within ±150 ms of a label is a hit. Prints
// precision, recall and F1 for each setting and writes
// data/eval/reports/<UTC time>/blink.json.
import { mkdirSync, readFileSync, readdirSync, writeFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

import { BlinkTracker, assignTracks } from '../../app/static/js/eye_blink_core.js';

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..');
const MATCH_TOLERANCE_MS = 150;
const FRAME_RATES = [null, 20, 15, 10]; // null = every captured frame
const CLOSE_THRESHOLDS = [0.5, 0.55, 0.6, 0.65, 0.7];
const OPEN_THRESHOLDS = [0.3, 0.35, 0.4];
const DEFAULTS = new BlinkTracker();

/** Keeps the samples a camera at `fps` would have delivered. */
export function subsample(samples, fps) {
  if (fps === null) return samples;
  const period = 1000 / fps;
  const kept = [];
  let due = -Infinity;
  for (const sample of samples) {
    if (sample.t >= due) {
      kept.push(sample);
      // Schedule from the previous due time, not the kept frame, so the rate stays at fps.
      due = (Number.isFinite(due) ? due : sample.t) + period;
      while (due <= sample.t) due += period;
    }
  }
  return kept;
}

/** Blink times (middle of each closure, ms) found in a trace, as the worker counts them. */
export function detectBlinks(samples, trackerOptions) {
  const tracks = new Map();
  let nextTrackId = 1;
  const blinks = [];
  for (const { t, faces } of samples) {
    const assigned = assignTracks(
      tracks,
      faces.map((face) => ({ x: face.x, y: face.y })),
      t,
      nextTrackId,
    );
    nextTrackId = assigned.nextTrackId;
    faces.forEach((face, index) => {
      const track = tracks.get(assigned.trackIds[index]);
      if (!track.options) {
        track.blinkTracker = new BlinkTracker(trackerOptions);
        track.options = trackerOptions;
      }
      const durationMs = track.blinkTracker.update(face.left, face.right, t);
      if (durationMs !== null) blinks.push(t - durationMs / 2);
    });
  }
  return blinks;
}

/** Greedy one-to-one matching of detections to labels within the tolerance. */
export function score(detected, labels) {
  const unmatched = [...labels];
  let hits = 0;
  for (const time of detected) {
    let best = -1;
    for (let i = 0; i < unmatched.length; i += 1) {
      const gap = Math.abs(unmatched[i] - time);
      if (gap <= MATCH_TOLERANCE_MS && (best < 0 || gap < Math.abs(unmatched[best] - time))) best = i;
    }
    if (best >= 0) {
      hits += 1;
      unmatched.splice(best, 1);
    }
  }
  return { tp: hits, fp: detected.length - hits, fn: labels.length - hits };
}

function loadClips(dataDir) {
  const clips = [];
  for (const name of readdirSync(dataDir).filter((file) => file.endsWith('.trace.json')).sort()) {
    const clip = name.slice(0, -'.trace.json'.length);
    const labelsPath = join(dataDir, `${clip}.labels.json`);
    let labels;
    try {
      labels = JSON.parse(readFileSync(labelsPath, 'utf8'));
    } catch {
      console.warn(`Skipping ${clip}: no readable ${clip}.labels.json.`);
      continue;
    }
    const trace = JSON.parse(readFileSync(join(dataDir, name), 'utf8'));
    if (!Array.isArray(trace.samples) || !Array.isArray(labels) || !labels.every(Number.isFinite)) {
      throw new Error(`${clip}: trace needs a samples array and labels must be an array of numbers.`);
    }
    clips.push({ clip, samples: trace.samples, labels });
  }
  return clips;
}

function main(argv) {
  const dataIndex = argv.indexOf('--data');
  const dataDir = resolve(dataIndex >= 0 ? argv[dataIndex + 1] : join(ROOT, 'data', 'eval', 'blink'));
  let clips;
  try {
    clips = loadClips(dataDir);
  } catch (error) {
    console.error(`Could not read ${dataDir}: ${error.message}`);
    return 1;
  }
  if (clips.length === 0) {
    console.error(`No labelled traces in ${dataDir}. See the header of this script for the layout.`);
    return 1;
  }

  const rows = [];
  for (const fps of FRAME_RATES) {
    for (const closeThreshold of CLOSE_THRESHOLDS) {
      for (const openThreshold of OPEN_THRESHOLDS) {
        const total = { tp: 0, fp: 0, fn: 0 };
        for (const { samples, labels } of clips) {
          const result = score(detectBlinks(subsample(samples, fps), { closeThreshold, openThreshold }), labels);
          total.tp += result.tp;
          total.fp += result.fp;
          total.fn += result.fn;
        }
        const precision = total.tp + total.fp ? total.tp / (total.tp + total.fp) : 0;
        const recall = total.tp + total.fn ? total.tp / (total.tp + total.fn) : 0;
        const f1 = precision + recall ? (2 * precision * recall) / (precision + recall) : 0;
        rows.push({ fps: fps ?? 'all', closeThreshold, openThreshold, ...total, precision, recall, f1 });
      }
    }
  }

  const labelled = clips.reduce((sum, clip) => sum + clip.labels.length, 0);
  console.log(`${clips.length} clips, ${labelled} labelled blinks, match tolerance ±${MATCH_TOLERANCE_MS} ms.`);
  console.log('fps   close open    TP   FP   FN  precision recall  F1');
  for (const row of rows) {
    const isDefault =
      row.closeThreshold === DEFAULTS.closeThreshold && row.openThreshold === DEFAULTS.openThreshold;
    console.log(
      `${String(row.fps).padEnd(5)} ${row.closeThreshold.toFixed(2)}  ${row.openThreshold.toFixed(2)} ` +
        `${String(row.tp).padStart(5)}${String(row.fp).padStart(5)}${String(row.fn).padStart(5)}  ` +
        `${row.precision.toFixed(3).padStart(9)} ${row.recall.toFixed(3).padStart(6)} ${row.f1.toFixed(3)}` +
        (isDefault ? '  <- current default' : ''),
    );
  }

  const stamp = new Date().toISOString().replace(/[:.]/g, '-');
  const reportDir = join(ROOT, 'data', 'eval', 'reports', stamp);
  mkdirSync(reportDir, { recursive: true });
  writeFileSync(
    join(reportDir, 'blink.json'),
    JSON.stringify({ clips: clips.map((c) => c.clip), labelled, toleranceMs: MATCH_TOLERANCE_MS, rows }, null, 2),
  );
  console.log(`Report: ${join(reportDir, 'blink.json')}`);
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  process.exitCode = main(process.argv.slice(2));
}
