import { useQuery } from '@tanstack/react-query';
import { CheckCircleIcon, PlayIcon } from '@phosphor-icons/react';
import { useId, useState, type ReactNode } from 'react';

import { useAuth } from '@/app/providers/AuthProvider';
import { usePreferences } from '@/app/providers/PreferencesProvider';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Segmented } from '@/components/ui/segmented';
import { SelectField } from '@/components/ui/select-field';
import { Switch } from '@/components/ui/switch';
import { PersonAvatar } from '@/features/people/shared/PersonAvatar';
import { signatureColor, useSignature } from '@/lib/signatures';
import type {
  ColorIntensity,
  Contrast,
  MotionPreference,
  TextSize,
  ThemePreference,
} from '@/lib/preferences';
import { ChimePlayer, loadChimeSettings, saveChimeSettings } from '@/services/audio/chimes';
import { peopleApi, peopleKeys } from '@/services/api/people';
import { useVoice } from '@/services/voice/useVoice';
import { COOLDOWN_OPTIONS, RATE_OPTIONS, type FeedbackMode } from '@/services/voice/voiceService';

const card = 'rounded-lg border border-border bg-surface px-5 py-4 shadow-card md:px-6';

const TEXT_SIZES = [
  { value: 'default', label: 'Standard' },
  { value: 'large', label: 'Large' },
  { value: 'larger', label: 'Largest' },
] as const satisfies readonly { value: TextSize; label: string }[];
const THEMES = [
  { value: 'light', label: 'Day' },
  { value: 'dark', label: 'Night' },
  { value: 'system', label: 'Like my device' },
] as const satisfies readonly { value: ThemePreference; label: string }[];
const CONTRASTS = [
  { value: 'standard', label: 'Standard' },
  { value: 'high', label: 'High' },
] as const satisfies readonly { value: Contrast; label: string }[];
const INTENSITIES = [
  { value: 'vivid', label: 'Vivid' },
  { value: 'calm', label: 'Calm' },
] as const satisfies readonly { value: ColorIntensity; label: string }[];
const MOTIONS = [
  { value: 'system', label: 'On' },
  { value: 'reduce', label: 'Reduced' },
] as const satisfies readonly { value: MotionPreference; label: string }[];
const MODES = [
  { value: 'webspeech', label: 'AARVI speaks' },
  { value: 'aria', label: 'My screen reader' },
] as const satisfies readonly { value: FeedbackMode; label: string }[];
const RATE_LABELS = ['Slower', 'Normal', 'Faster', 'Very fast'];

function Group({ title, children }: { title: string; children: ReactNode }) {
  const id = useId();
  return (
    <section aria-labelledby={id} className={card}>
      <h2 id={id} className="mb-1 text-base font-semibold text-text-2">
        {title}
      </h2>
      <div className="divide-y divide-border">{children}</div>
    </section>
  );
}

function Row({ title, hint, children }: { title: string; hint?: string; children: ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-2 py-3">
      <div className="min-w-0">
        <p className="font-semibold text-text">{title}</p>
        {hint && <p className="text-sm text-text-2">{hint}</p>}
      </div>
      {children}
    </div>
  );
}

function Preview({ onPlay }: { onPlay: (name: string) => void }) {
  // Names are admin-only ([I6] #211): signed out, the preview uses "Your visitor".
  const { canSeeAdminData } = useAuth();
  const people = useQuery({
    queryKey: peopleKeys.list(''),
    queryFn: ({ signal }) => peopleApi.list('', signal),
    enabled: canSeeAdminData,
  });
  const person = people.data?.persons[0];
  const signature = useSignature(person?.id ?? 1);
  const name = person?.name ?? 'Your visitor';
  return (
    <div className="flex flex-col gap-3">
      <p className="text-text-2">Preview</p>
      <div
        aria-hidden="true"
        className="rounded-lg p-5"
        style={{
          background: `linear-gradient(180deg, ${signatureColor(signature)}, color-mix(in srgb, ${signatureColor(signature)} 55%, var(--c-surface)))`,
        }}
      >
        <Badge tone="success" className="bg-surface">
          <CheckCircleIcon weight="fill" />
          Recognised
        </Badge>
        <div className="mt-3 flex items-center gap-4">
          <PersonAvatar src={person?.image_url ?? null} className="size-20 ring-4" />
          <p className="min-w-0 truncate font-heading text-5xl leading-none font-semibold text-on-sig">
            {name}
          </p>
        </div>
        <p className="mt-4 text-on-sig">Just now</p>
      </div>
      <Button
        variant="primary"
        size="lg"
        onClick={() => {
          onPlay(name);
        }}
      >
        <PlayIcon weight="fill" aria-hidden="true" />
        Play sample announcement
      </Button>
      <p className="text-sm text-text-2">Changes apply straight away on this device.</p>
    </div>
  );
}

/** Settings › Comfort (#194): how AARVI looks, speaks and sounds, saved on this device only. */
export function ComfortPage() {
  const { preferences, setPreference } = usePreferences();
  const { settings, voices, voice, available } = useVoice();
  const [chimes, setChimes] = useState(loadChimeSettings);
  const [player] = useState(() => new ChimePlayer());

  const updateChimes = (next: { enabled?: boolean; volume?: number }) => {
    saveChimeSettings(next);
    setChimes(loadChimeSettings());
  };

  const play = (name: string) => {
    player.unlock();
    player.playMatch('sample');
    voice.announce(`Recognized ${name}.`, 'urgent');
  };

  const rateIndex = Math.max(
    0,
    RATE_OPTIONS.findIndex((rate) => Math.abs(rate - settings.rate) < 0.01),
  );
  const rates = RATE_OPTIONS.map((rate, i) => ({
    value: String(rate),
    label: RATE_LABELS[i] ?? `${String(rate)}×`,
  }));
  const cooldowns = COOLDOWN_OPTIONS.map((ms) => ({ value: String(ms), label: `${String(ms / 1000)} s` }));

  return (
    <>
      <h1 tabIndex={-1} className="sr-only">
        Comfort
      </h1>
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-[minmax(0,24rem)_minmax(0,1fr)] lg:gap-7">
        <div className="lg:sticky lg:top-28 lg:self-start">
          <Preview onPlay={play} />
        </div>
        <div className="flex flex-col gap-4">
          <Group title="Text and display">
            <Row title="Text size" hint="Everything grows, including buttons">
              <Segmented
                label="Text size"
                value={preferences.textSize}
                options={TEXT_SIZES}
                onChange={(value) => {
                  setPreference('textSize', value);
                }}
              />
            </Row>
            <Row title="Theme">
              <Segmented
                label="Theme"
                value={preferences.theme}
                options={THEMES}
                onChange={(value) => {
                  setPreference('theme', value);
                }}
              />
            </Row>
            <Row title="Contrast">
              <Segmented
                label="Contrast"
                value={preferences.contrast}
                options={CONTRASTS}
                onChange={(value) => {
                  setPreference('contrast', value);
                }}
              />
            </Row>
            <Row title="Colour intensity" hint="Calm keeps colour to thin bands">
              <Segmented
                label="Colour intensity"
                value={preferences.colorIntensity}
                options={INTENSITIES}
                onChange={(value) => {
                  setPreference('colorIntensity', value);
                }}
              />
            </Row>
            <Row title="Motion" hint="Reduced also follows your device setting">
              <Segmented
                label="Motion"
                value={preferences.motion}
                options={MOTIONS}
                onChange={(value) => {
                  setPreference('motion', value);
                }}
              />
            </Row>
          </Group>

          <Group title="Voice">
            <Row
              title="How results are given"
              hint="Choose “My screen reader” with NVDA, JAWS, VoiceOver or TalkBack"
            >
              <Segmented
                label="How results are given"
                value={settings.mode}
                options={MODES}
                onChange={(value) => {
                  voice.setMode(value);
                }}
              />
            </Row>
            {!available && settings.mode === 'webspeech' && (
              <p role="note" className="py-3 text-sm text-warning">
                This browser cannot speak. Results are sent to your screen reader instead.
              </p>
            )}
            <Row title="Speech speed">
              <Segmented
                label="Speech speed"
                value={String(RATE_OPTIONS[rateIndex] ?? 1)}
                options={rates}
                onChange={(value) => {
                  voice.setRate(Number(value));
                }}
              />
            </Row>
            <Row title="Say the same name again after">
              <Segmented
                label="Say the same name again after"
                value={String(settings.cooldownMs)}
                options={cooldowns}
                onChange={(value) => {
                  voice.setCooldown(Number(value));
                }}
              />
            </Row>
            <Row title="Voice">
              <SelectField
                label="Voice"
                hideLabel
                className="w-72 max-w-full"
                value={settings.voiceId ?? ''}
                disabled={settings.mode === 'aria' || voices.length === 0}
                onChange={(event) => {
                  voice.setVoice(event.target.value || null);
                }}
                options={[
                  { value: '', label: 'Browser default' },
                  ...voices.map((v) => ({
                    value: v.id,
                    label: `${v.name} (${v.lang})${v.local ? '' : ' · online'}`,
                  })),
                ]}
              />
            </Row>
            <Row title="Speech volume">
              <VolumeSlider
                label="Speech volume"
                value={settings.volume}
                onChange={(value) => {
                  voice.setVolume(value);
                }}
              />
            </Row>
          </Group>

          <Group title="Sounds">
            <Row title="Chimes" hint="A short chime before each name">
              <div className="flex items-center gap-5">
                <VolumeSlider
                  label="Chime volume"
                  value={chimes.volume}
                  disabled={!chimes.enabled}
                  onChange={(value) => {
                    updateChimes({ volume: value });
                  }}
                />
                <Switch
                  label={<span className="sr-only">Chimes</span>}
                  checked={chimes.enabled}
                  onChange={(event) => {
                    updateChimes({ enabled: event.target.checked });
                  }}
                />
              </div>
            </Row>
          </Group>
        </div>
      </div>
    </>
  );
}

function VolumeSlider({
  label,
  value,
  disabled,
  onChange,
}: {
  label: string;
  value: number;
  disabled?: boolean;
  onChange: (value: number) => void;
}) {
  const id = useId();
  return (
    <span className="flex items-center gap-3">
      <label htmlFor={id} className="sr-only">
        {label}
      </label>
      <input
        id={id}
        type="range"
        min={0}
        max={100}
        step={5}
        value={Math.round(value * 100)}
        disabled={disabled}
        aria-valuetext={`${String(Math.round(value * 100))}%`}
        onChange={(event) => {
          onChange(Number(event.target.value) / 100);
        }}
        className="h-12 w-40 cursor-pointer accent-(--c-accent-text) disabled:cursor-not-allowed disabled:opacity-50"
      />
      <span className="tabular w-10 text-right text-sm text-text-2">{Math.round(value * 100)}%</span>
    </span>
  );
}
