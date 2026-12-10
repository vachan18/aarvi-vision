import type { Face, RecognitionResult } from '@/services/api/recognition';

/**
 * What AARVI says after a scan, ported from recognition.js so the wording and
 * the repeat policy stay the same. Pure functions: easy to test, no timers.
 */

const EXPRESSION_WORDS: Record<string, string> = {
  happy: 'smiling',
  neutral: 'neutral',
  sad: 'sad',
  surprised: 'surprised',
  angry: 'frowning or angry',
  fearful: 'fearful',
};

/**
 * The expression to speak. On a live stream the server sends `stable_label`, the expression held
 * over recent frames, or null while it flickers; older servers and single images fall back to
 * this frame's classified label.
 */
export function describeExpression(face: Pick<Face, 'expression'>): string | null {
  const expression = face.expression;
  if (!expression) return null;
  const label =
    expression.stable_label !== undefined
      ? expression.stable_label
      : expression.status === 'classified'
        ? expression.label
        : null;
  if (!label) return null;
  return EXPRESSION_WORDS[label.toLowerCase()] ?? label;
}

/**
 * Honest wording: a match is "recognized", an expression is only an estimate. A face whose name
 * is still being confirmed is never named: alone, it keeps AARVI quiet until the name is
 * confirmed or ruled out.
 */
export function generateAnnouncement(result: RecognitionResult, hadPeopleBefore: boolean): string | null {
  const faces = result.faces;
  if (result.faces_count === 0 || faces.length === 0) {
    return hadPeopleBefore ? 'No face is in view right now.' : null;
  }

  const [face] = faces;
  if (faces.length === 1 && face) {
    const expression = describeExpression(face);
    if (face.status === 'recognized') {
      const name = face.name ?? 'a registered person';
      return expression
        ? `Recognized ${name}. Estimated visible expression: ${expression}.`
        : `Recognized ${name}.`;
    }
    if (face.status === 'confirming') return null;
    if (face.status === 'uncertain') return 'I couldn’t confirm who this is. Try again with a clearer view.';
    return expression
      ? `Person not recognized. Estimated visible expression: ${expression}.`
      : 'Person not recognized.';
  }

  const recognized = faces.filter((f) => f.status === 'recognized');
  const unknown = faces.filter((f) => f.status === 'unknown');
  const uncertain = faces.filter((f) => f.status === 'uncertain');
  const confirming = faces.filter((f) => f.status === 'confirming');
  const parts: string[] = [];
  if (recognized.length > 0)
    parts.push(`Recognized ${recognized.map((f) => f.name ?? 'a registered person').join(' and ')}`);
  if (unknown.length > 0)
    parts.push(`${unknown.length} ${unknown.length > 1 ? 'people' : 'person'} not recognized`);
  if (uncertain.length > 0) {
    parts.push(`${uncertain.length} ${uncertain.length > 1 ? 'people' : 'person'} with uncertain identity`);
  }
  if (confirming.length > 0) {
    parts.push(`${confirming.length} ${confirming.length > 1 ? 'people' : 'person'} still being identified`);
  }
  return `Detected ${faces.length} people: ${parts.join(', ')}.`;
}

export interface AnnouncementState {
  /** Who was in view after the previous scan: person_<id>, "unknown" or "uncertain". */
  peopleInScene: string[];
  lastMessage: string;
  lastSpokenAt: number;
}

export const INITIAL_ANNOUNCEMENT_STATE: AnnouncementState = {
  peopleInScene: [],
  lastMessage: '',
  lastSpokenAt: 0,
};

/** A change of message is spoken only after this gap, so live mode does not chatter. */
export const CHANGE_GAP_MS = 3000;

export interface AnnouncementDecision {
  /** Text to speak now, or null to stay quiet. */
  speak: string | null;
  /** A new person entered the view: worth interrupting whatever is being said. */
  urgent: boolean;
  /** The message for this scan (shown as "Latest update" even when not spoken). */
  message: string | null;
  next: AnnouncementState;
}

function sceneKey(face: Face): string {
  if (face.status === 'recognized') return `person_${face.person_id ?? 'unknown'}`;
  return face.status;
}

/**
 * Decide whether to speak after a scan:
 * 1. someone new entered the view: speak now, prefixed "<name> entered the view";
 * 2. the message changed and at least 3 s passed: speak;
 * 3. the same message: repeat only after the user's cooldown.
 */
export function decideAnnouncement(
  state: AnnouncementState,
  result: RecognitionResult,
  now: number,
  cooldownMs: number,
): AnnouncementDecision {
  const message = generateAnnouncement(result, state.peopleInScene.length > 0);
  if (!message) {
    return { speak: null, urgent: false, message: null, next: { ...state, peopleInScene: [] } };
  }

  const current = result.faces.map(sceneKey);
  const hasNewPerson = current.some((key) => !state.peopleInScene.includes(key));
  const isFirstDetection = state.peopleInScene.length === 0;

  let text = message;
  if (hasNewPerson && !isFirstDetection) {
    const newNames = result.faces
      .filter((f) => f.status === 'recognized' && !state.peopleInScene.includes(sceneKey(f)))
      .map((f) => f.name ?? 'A registered person');
    const newUnknown = current.some(
      (key) => (key === 'unknown' || key === 'uncertain') && !state.peopleInScene.includes(key),
    );
    if (newNames.length > 0) text = `${newNames.join(' and ')} entered the view. ${message}`;
    else if (newUnknown) text = `A new visitor entered the view. ${message}`;
  }

  const elapsed = now - state.lastSpokenAt;
  const shouldSpeak =
    hasNewPerson || (text !== state.lastMessage ? elapsed >= CHANGE_GAP_MS : elapsed >= cooldownMs);

  return {
    speak: shouldSpeak ? text : null,
    urgent: hasNewPerson && !isFirstDetection,
    message: text,
    next: {
      peopleInScene: current,
      lastMessage: shouldSpeak ? text : state.lastMessage,
      lastSpokenAt: shouldSpeak ? now : state.lastSpokenAt,
    },
  };
}
