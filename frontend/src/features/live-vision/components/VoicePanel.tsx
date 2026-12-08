import {
  ArrowCounterClockwiseIcon,
  ArrowRightIcon,
  PersonArmsSpreadIcon,
  SpeakerHighIcon,
} from '@phosphor-icons/react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { SelectField } from '@/components/ui/select-field';
import { cn } from '@/lib/cn';
import { VOICE_STATUS_TEXT, useVoice } from '@/services/voice/useVoice';
import { COOLDOWN_OPTIONS, RATE_OPTIONS } from '@/services/voice/voiceService';

const RATE_LABELS: Record<number, string> = {
  0.8: 'Slower (0.8×)',
  1: 'Normal (1.0×)',
  1.2: 'Faster (1.2×)',
  1.5: 'Very fast (1.5×)',
};

/** Spoken feedback controls: what was said last, mute, repeat, and how AARVI speaks. */
/** `quickControls`: Who's here shows Mute and Repeat beside the answer, so the panel can leave them out. */
export function VoicePanel({ quickControls = true }: { quickControls?: boolean } = {}) {
  const { status, muted, settings, lastMessage, messageId, voices, available, voice } = useVoice();
  const speaking = status === 'speaking';
  const tone =
    status === 'speaking' ? 'accent' : status === 'ready' || status === 'aria' ? 'success' : 'warning';

  return (
    <section aria-labelledby="speech-heading" className="rounded-lg border border-border bg-surface">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div>
          <h2 id="speech-heading" className="text-lg font-semibold text-text">
            Voice feedback
          </h2>
          <p className="text-sm text-text-2">Spoken updates for each scan</p>
        </div>
        <Badge tone={tone} role="status" aria-live="polite">
          {VOICE_STATUS_TEXT[status]}
        </Badge>
      </header>

      <div className="flex flex-col gap-4 px-5 py-4">
        <div className="flex items-center gap-4 rounded-md border border-border bg-raised p-3">
          {/* Decorative: shows that speech is playing. Still when idle or with reduced motion. */}
          <div className="flex h-7 items-center gap-[3px]" aria-hidden="true">
            {Array.from({ length: 10 }, (_, i) => (
              <span
                key={i}
                className={cn(
                  'w-[3px] rounded-full bg-accent',
                  speaking ? 'animate-[voice-bar_900ms_ease-in-out_infinite]' : 'h-1.5 opacity-50',
                )}
                style={speaking ? { animationDelay: `${(i % 5) * 90}ms`, height: '1.5rem' } : undefined}
              />
            ))}
          </div>
          <div className="min-w-0">
            <p className="text-sm font-semibold text-text-3">Latest update</p>
            <p className="text-base text-text" key={messageId}>
              {lastMessage || 'Start the camera to begin. Recognition updates appear here.'}
            </p>
          </div>
        </div>

        {quickControls && (
          <div className="flex flex-wrap gap-2">
            {/* Fixed label with a pressed state, rather than a label that flips. */}
            <Button
              size="sm"
              aria-pressed={muted}
              disabled={!available || settings.mode === 'aria'}
              onClick={() => {
                voice.setMuted(!muted);
              }}
            >
              <SpeakerHighIcon aria-hidden="true" />
              Mute voice
            </Button>
            <Button
              size="sm"
              variant="ghost"
              disabled={!lastMessage}
              onClick={() => {
                voice.repeat();
              }}
            >
              <ArrowCounterClockwiseIcon aria-hidden="true" />
              Repeat
            </Button>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <SelectField
            label="Feedback mode"
            value={settings.mode}
            onChange={(e) => {
              voice.setMode(e.target.value === 'aria' ? 'aria' : 'webspeech');
            }}
            options={[
              { value: 'webspeech', label: 'Spoken voice' },
              { value: 'aria', label: 'Screen reader announcements' },
            ]}
          />
          <SelectField
            label="Speech speed"
            value={settings.rate.toFixed(1)}
            disabled={settings.mode === 'aria'}
            onChange={(e) => {
              voice.setRate(Number(e.target.value));
            }}
            options={RATE_OPTIONS.map((rate) => ({
              value: rate.toFixed(1),
              label: RATE_LABELS[rate] ?? `${rate}×`,
            }))}
          />
          <SelectField
            label="Repeat cooldown"
            value={String(settings.cooldownMs)}
            onChange={(e) => {
              voice.setCooldown(Number(e.target.value));
            }}
            options={COOLDOWN_OPTIONS.map((ms) => ({ value: String(ms), label: `${ms / 1000} seconds` }))}
          />
          <SelectField
            label="Voice"
            value={settings.voiceId ?? ''}
            disabled={settings.mode === 'aria' || voices.length === 0}
            onChange={(e) => {
              voice.setVoice(e.target.value || null);
            }}
            options={[
              { value: '', label: 'Browser default' },
              ...voices.map((v) => ({
                value: v.id,
                label: `${v.name} (${v.lang})${v.local ? '' : ' · online'}`,
              })),
            ]}
          />
        </div>

        <div className="flex flex-col gap-1.5">
          <label htmlFor="speech-volume" className="text-sm font-medium text-text-2">
            Speech volume: <span className="tabular text-text">{Math.round(settings.volume * 100)}%</span>
          </label>
          <input
            id="speech-volume"
            type="range"
            min={0}
            max={1}
            step={0.05}
            value={settings.volume}
            disabled={settings.mode === 'aria'}
            onChange={(e) => {
              voice.setVolume(Number(e.target.value));
            }}
            className="w-full accent-[var(--c-accent)]"
          />
        </div>

        <p className="text-sm text-text-2">
          Spoken announcements describe visible facial cues as probabilistic estimates, not definitive
          emotional states.
        </p>
        <a
          href="/accessibility"
          className="inline-flex items-center gap-2 self-start rounded-md text-sm font-medium text-accent-text hover:underline"
        >
          <PersonArmsSpreadIcon aria-hidden="true" className="size-4" />
          More voice and accessibility settings
          <ArrowRightIcon aria-hidden="true" className="size-4" />
        </a>
      </div>
    </section>
  );
}
