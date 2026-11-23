import { useCallback } from 'react';

import { getVoiceService } from '@/services/voice/voiceService';

/** "Hear name": say the name the way recognition announcements will (manage.js / person_detail.js). */
export function useHearName() {
  return useCallback((name: string) => {
    getVoiceService().announce(name, 'urgent');
  }, []);
}
