import { useSyncExternalStore } from 'react';

import { getVoiceService, type VoiceService, type VoiceState } from './voiceService';

/** Current voice state plus the shared service that changes it. */
export function useVoice(): VoiceState & { voice: VoiceService } {
  const voice = getVoiceService();
  const state = useSyncExternalStore(voice.subscribe, voice.getSnapshot, voice.getSnapshot);
  return { ...state, voice };
}

export const VOICE_STATUS_TEXT: Record<VoiceState['status'], string> = {
  ready: 'Voice feedback ready',
  speaking: 'Speaking',
  muted: 'Voice muted',
  aria: 'Screen reader announcements',
  unavailable: 'Spoken feedback unavailable in this browser',
  error: 'Voice could not play',
};
