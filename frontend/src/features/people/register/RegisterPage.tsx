import { zodResolver } from '@hookform/resolvers/zod';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import {
  ArrowLeftIcon,
  ArrowRightIcon,
  CheckCircleIcon,
  CheckIcon,
  ShieldCheckIcon,
  UserPlusIcon,
  WarningIcon,
} from '@phosphor-icons/react';
import { useEffect, useRef, useState, type ReactNode, type Ref } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { Link } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button, buttonVariants } from '@/components/ui/button';
import { ErrorSummary, type FieldProblem } from '@/components/ui/error-summary';
import { CheckboxField, TextField } from '@/components/ui/form-field';
import { Panel } from '@/components/ui/panel';
import { cn } from '@/lib/cn';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { Person } from '@/services/api/schemas';

import { plural } from '../shared/format';
import { CameraStudio } from './CameraStudio';
import { POSE_SLOTS, poseSlot, slotInputId } from './poses';
import { PoseSlots } from './PoseSlots';
import {
  DETAIL_FIELDS,
  DETAILS_DEFAULTS,
  detailFieldId,
  detailsSchema,
  RETENTION_MAX_DAYS,
  RETENTION_MIN_DAYS,
  type DetailsForm,
} from './registerSchema';
import { useDuplicateName } from './useDuplicateName';
import { filledCount, usePhotoSlots, type SlotPhoto } from './usePhotoSlots';

type Step = 1 | 2 | 3 | 'done';

const STEPS = [
  { step: 1, label: 'Details & consent' },
  { step: 2, label: 'Reference photos' },
  { step: 3, label: 'Review & register' },
] as const;

function cameraSupported(): boolean {
  // Missing on insecure origins and old browsers, whatever the DOM types say.
  const media = (navigator as { mediaDevices?: MediaDevices }).mediaDevices;
  return typeof media?.getUserMedia === 'function';
}

function describeSubmitError(error: unknown): string {
  if (!(error instanceof ApiError)) return 'Registration failed. Try again.';
  if (error.isRateLimited) {
    const wait = error.options.retryAfter;
    return `Too many registrations in a short time. Wait ${wait ? plural(wait, 'second') : 'a minute'}, then select Register again.`;
  }
  if (error.needsAdmin)
    return 'Registering people needs the admin passcode. Select Register again to sign in.';
  return error.message;
}

/** Three-step registration (port of register.js and register_wizard.js). */
export function RegisterPage() {
  const queryClient = useQueryClient();
  const [step, setStep] = useState<Step>(1);
  const [detailsAttempted, setDetailsAttempted] = useState(0);
  const [photoProblems, setPhotoProblems] = useState<FieldProblem[]>([]);
  const [photoAttempt, setPhotoAttempt] = useState(0);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [registered, setRegistered] = useState<Person | null>(null);
  const [studioIndex, setStudioIndex] = useState<number | null>(null);
  const [cameraAvailable] = useState(cameraSupported);
  const { slots, setPhoto, clear, clearAll } = usePhotoSlots();
  const photoCount = filledCount(slots);

  const addPhoto = (index: number, blob: Blob, filename: string, source: SlotPhoto['source']) => {
    void setPhoto(index, blob, filename, source).then((ok) => {
      if (ok) return;
      setPhotoProblems([
        { fieldId: slotInputId(index), message: `“${filename}” could not be read. Try another photo.` },
      ]);
      setPhotoAttempt((n) => n + 1);
    });
  };

  const {
    register,
    control,
    handleSubmit,
    getValues,
    reset,
    setFocus,
    formState: { errors },
  } = useForm<DetailsForm>({
    resolver: zodResolver(detailsSchema),
    defaultValues: DETAILS_DEFAULTS,
    // Errors appear after Continue, then update as the user types or ticks (never on blur,
    // which would move the page while the pointer is on its way to the next control).
    mode: 'onSubmit',
    reValidateMode: 'onChange',
    // The error summary takes focus and links to each field.
    shouldFocusError: false,
  });
  const [name, isGuest, expiresInDays] = useWatch({ control, name: ['name', 'isGuest', 'expiresInDays'] });
  const duplicate = useDuplicateName(name);

  // Move focus to the new step's heading (or the name field after "Register another").
  // Only one step is shown at a time, so one ref serves every heading.
  const headingRef = useRef<HTMLHeadingElement>(null);
  const focusOnStep = useRef<'heading' | 'name' | null>(null);
  useEffect(() => {
    const target = focusOnStep.current;
    focusOnStep.current = null;
    if (target === 'name') setFocus('name');
    else if (target === 'heading') headingRef.current?.focus();
  }, [step, setFocus]);

  const goTo = (next: Step, focus: 'heading' | 'name' = 'heading') => {
    focusOnStep.current = focus;
    setStep(next);
  };

  const detailProblems: FieldProblem[] =
    detailsAttempted > 0
      ? DETAIL_FIELDS.flatMap((field) => {
          const message = errors[field]?.message;
          return message ? [{ fieldId: detailFieldId(field), message }] : [];
        })
      : [];

  const continueFromDetails = () =>
    handleSubmit(
      () => {
        setDetailsAttempted((n) => n + 1);
        goTo(2);
      },
      () => {
        setDetailsAttempted((n) => n + 1);
      },
    )();

  const continueFromPhotos = () => {
    if (photoCount === 0) {
      setPhotoProblems([{ fieldId: slotInputId(0), message: 'Add at least one photo to continue.' }]);
      setPhotoAttempt((n) => n + 1);
      return;
    }
    setPhotoProblems([]);
    goTo(3);
  };

  const create = useMutation({
    mutationFn: peopleApi.create,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: peopleKeys.all });
    },
  });

  const submit = async () => {
    setSubmitError(null);
    const values = getValues();
    const photos = slots.flatMap((slot, index) => {
      const { pose } = poseSlot(index);
      return slot
        ? [{ pose, file: slot.blob, filename: slot.source === 'camera' ? `${pose}.jpg` : slot.filename }]
        : [];
    });
    try {
      const { person } = await create.mutateAsync({
        name: values.name.trim(),
        isGuest: values.isGuest,
        ...(values.isGuest && { expiresInDays: Number(values.expiresInDays) }),
        photos,
      });
      setRegistered(person);
      goTo('done');
    } catch (error) {
      setSubmitError(describeSubmitError(error));
    }
  };

  const registerAnother = () => {
    reset(DETAILS_DEFAULTS);
    clearAll();
    setDetailsAttempted(0);
    setPhotoProblems([]);
    setSubmitError(null);
    setRegistered(null);
    goTo(1, 'name');
  };

  return (
    <div className="mx-auto max-w-4xl">
      <PageHeader
        eyebrow="Workspace"
        title="Register a person"
        icon={UserPlusIcon}
        lead="Add someone with their consent and a few reference photos. AARVI then recognises them and says their name."
      />

      {step !== 'done' && (
        <nav aria-label="Registration steps" className="mb-6">
          <ol className="grid grid-cols-3 gap-2">
            {STEPS.map(({ step: n, label }) => {
              const current = step === n;
              const complete = typeof step === 'number' && n < step;
              return (
                <li
                  key={n}
                  aria-current={current ? 'step' : undefined}
                  className={cn(
                    'flex items-center gap-2 rounded-md border px-3 py-2 text-sm',
                    current ? 'border-accent bg-accent-soft text-accent-text' : 'border-border text-text-2',
                  )}
                >
                  <span
                    aria-hidden="true"
                    className={cn(
                      'flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold',
                      complete ? 'border-success bg-success-soft text-success' : 'border-current',
                    )}
                  >
                    {complete ? <CheckIcon className="size-3.5" /> : n}
                  </span>
                  {complete ? (
                    <button
                      type="button"
                      className="truncate text-left underline-offset-2 hover:underline"
                      onClick={() => {
                        goTo(n);
                      }}
                    >
                      <span className="sr-only">Completed: </span>
                      {label}
                    </button>
                  ) : (
                    <span className="truncate">{label}</span>
                  )}
                </li>
              );
            })}
          </ol>
        </nav>
      )}

      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          if (step === 1) void continueFromDetails();
          else if (step === 2) continueFromPhotos();
          else if (step === 3 && !create.isPending) void submit();
        }}
      >
        {step === 1 && (
          <StepPanel headingRef={headingRef} title="Person details" subtitle="Step 1 of 3: name and consent">
            <ErrorSummary problems={detailProblems} focusKey={detailsAttempted} />
            <TextField
              id={detailFieldId('name')}
              label="Full name"
              required
              autoComplete="off"
              maxLength={100}
              hint="Spoken announcements use this exact name when the person is recognised."
              error={errors.name?.message}
              {...register('name')}
            />
            {duplicate && (
              <p role="status" className="flex gap-2 rounded-md bg-warning-soft px-3 py-2 text-sm text-text">
                <WarningIcon aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-warning" />
                <span>
                  A person named “{duplicate.name}” is already registered (ID #{duplicate.id}).{' '}
                  <Link to={`/person/${duplicate.id}`} className="font-medium text-accent-text underline">
                    View their profile
                  </Link>{' '}
                  or continue to register a separate profile.
                </span>
              </p>
            )}
            <CheckboxField
              id={detailFieldId('consent')}
              required
              label={
                <>
                  <strong>I have this person’s consent.</strong> They have given explicit permission to store
                  and process their facial image on this device.
                </>
              }
              error={errors.consent?.message}
              {...register('consent')}
            />
            <CheckboxField
              id="register-isGuest"
              label={<strong>Temporary visitor</strong>}
              hint="The profile, photos and face data are deleted automatically after the number of days you choose."
              {...register('isGuest')}
            />
            {isGuest && (
              <TextField
                id={detailFieldId('expiresInDays')}
                label="Delete after (days)"
                type="number"
                inputMode="numeric"
                min={RETENTION_MIN_DAYS}
                max={RETENTION_MAX_DAYS}
                required
                className="max-w-48"
                error={errors.expiresInDays?.message}
                {...register('expiresInDays')}
              />
            )}
            <aside
              aria-labelledby="privacy-heading"
              className="flex gap-3 rounded-lg border border-border bg-sunken p-4"
            >
              <ShieldCheckIcon aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-accent-text" />
              <div>
                <h3 id="privacy-heading" className="font-semibold text-text">
                  Biometric data &amp; privacy
                </h3>
                <p className="mt-1 text-sm text-text-2">
                  Facial images are sensitive biometric data. Registered photos are encrypted, stored by AARVI
                  and used only to recognise this person. They are never sent to a third-party service.
                  Deleting the person from Manage people removes their photos and face data.
                </p>
              </div>
            </aside>
            <StepActions>
              <Link to="/manage" className={buttonVariants({ variant: 'ghost' })}>
                Cancel
              </Link>
              <Button type="submit" variant="primary">
                Continue
                <ArrowRightIcon aria-hidden="true" />
              </Button>
            </StepActions>
          </StepPanel>
        )}

        {step === 2 && (
          <StepPanel
            headingRef={headingRef}
            title="Reference photos"
            subtitle="Step 2 of 3: one clear frontal photo is needed. Three or four angles give the most reliable recognition."
          >
            <ErrorSummary problems={photoProblems} focusKey={photoAttempt} />
            <PoseSlots
              slots={slots}
              cameraAvailable={cameraAvailable}
              onPhoto={(index, file) => {
                setPhotoProblems([]);
                addPhoto(index, file, file.name, 'upload');
              }}
              onRemove={clear}
              onOpenCamera={setStudioIndex}
              onProblems={(messages) => {
                setPhotoProblems(messages.map((message) => ({ fieldId: 'photo-bulk-input', message })));
                if (messages.length) setPhotoAttempt((n) => n + 1);
              }}
            />
            <StepActions>
              <Button
                variant="ghost"
                onClick={() => {
                  goTo(1);
                }}
              >
                <ArrowLeftIcon aria-hidden="true" />
                Back
              </Button>
              <Button type="submit" variant="primary">
                Continue
                <ArrowRightIcon aria-hidden="true" />
              </Button>
            </StepActions>
          </StepPanel>
        )}

        {step === 3 && (
          <StepPanel
            headingRef={headingRef}
            title="Review & register"
            subtitle="Step 3 of 3: check everything before saving"
          >
            {submitError && (
              <div
                role="alert"
                className="flex gap-2 rounded-lg border-2 border-danger bg-danger-soft p-4 text-danger"
              >
                <WarningIcon aria-hidden="true" className="mt-0.5 size-5 shrink-0" />
                <p className="font-medium">{submitError}</p>
              </div>
            )}
            <dl className="grid grid-cols-1 gap-x-6 gap-y-3 sm:grid-cols-[max-content_1fr]">
              <dt className="font-medium text-text-2">Name</dt>
              <dd className="text-text">{name.trim()}</dd>
              <dt className="font-medium text-text-2">Consent</dt>
              <dd className="text-text">Given</dd>
              <dt className="font-medium text-text-2">Profile</dt>
              <dd className="text-text">
                {isGuest
                  ? `Temporary visitor, deleted after ${plural(Number(expiresInDays), 'day')}`
                  : 'Standard (kept until you delete it)'}
              </dd>
              <dt className="font-medium text-text-2">Photos</dt>
              <dd>
                <ul className="flex flex-wrap gap-3">
                  {POSE_SLOTS.map(({ index, pose, label }) => {
                    const slot = slots[index];
                    return slot ? (
                      <li key={pose} className="flex flex-col items-center gap-1">
                        <img src={slot.previewUrl} alt="" className="size-20 rounded-md object-cover" />
                        <span className="text-xs text-text-2">{label}</span>
                      </li>
                    ) : null;
                  })}
                </ul>
              </dd>
            </dl>
            <StepActions>
              <Button
                variant="ghost"
                disabled={create.isPending}
                onClick={() => {
                  goTo(2);
                }}
              >
                <ArrowLeftIcon aria-hidden="true" />
                Back
              </Button>
              <Button type="submit" variant="primary" disabled={create.isPending}>
                {create.isPending ? 'Registering…' : `Register ${plural(photoCount, 'photo')}`}
              </Button>
            </StepActions>
          </StepPanel>
        )}
      </form>

      {step === 'done' && registered && (
        <Panel>
          <div role="status" className="flex flex-col items-center gap-3 py-6 text-center">
            <CheckCircleIcon aria-hidden="true" className="size-12 text-success" />
            <h2 ref={headingRef} tabIndex={-1} className="text-2xl font-semibold text-text">
              {registered.name} is registered
            </h2>
            <p className="text-text-2">
              Saved with {plural(registered.images_count, 'photo')}.{' '}
              {registered.is_guest ? <Badge tone="warning">Temporary visitor</Badge> : null}
            </p>
            <div className="mt-2 flex flex-wrap justify-center gap-2">
              <Button variant="primary" onClick={registerAnother}>
                <UserPlusIcon aria-hidden="true" />
                Register another
              </Button>
              <Link to={`/person/${registered.id}`} className={buttonVariants({ variant: 'secondary' })}>
                View profile
              </Link>
              <Link to="/manage" className={buttonVariants({ variant: 'ghost' })}>
                Manage people
              </Link>
            </div>
          </div>
        </Panel>
      )}

      <CameraStudio
        startIndex={studioIndex}
        filled={slots.map(Boolean)}
        onCapture={(index, blob) => {
          setPhotoProblems([]);
          addPhoto(index, blob, `${poseSlot(index).pose}.jpg`, 'camera');
        }}
        onClose={() => {
          setStudioIndex(null);
        }}
      />
    </div>
  );
}

function StepPanel({
  headingRef,
  title,
  subtitle,
  children,
}: {
  headingRef: Ref<HTMLHeadingElement>;
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby="register-step-heading" className="rounded-lg border border-border bg-surface">
      <header className="border-b border-border px-5 py-4">
        <h2
          id="register-step-heading"
          ref={headingRef}
          tabIndex={-1}
          className="text-lg font-semibold text-text"
        >
          {title}
        </h2>
        <p className="mt-0.5 text-sm text-text-2">{subtitle}</p>
      </header>
      <div className="flex flex-col gap-5 px-5 py-5">{children}</div>
    </section>
  );
}

function StepActions({ children }: { children: ReactNode }) {
  return <div className="flex flex-wrap justify-between gap-2 border-t border-border pt-4">{children}</div>;
}
