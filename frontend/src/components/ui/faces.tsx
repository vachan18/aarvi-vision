import { QuestionIcon } from '@phosphor-icons/react';

import { cn } from '@/lib/cn';

/**
 * The Signature shapes (docs/design-architecture.md): a known person is their photo in a filled
 * ring of their colour (PersonAvatar); someone new is a dashed outline; "not sure" is a hatched disc.
 * Shape carries the meaning as well as colour, so it reads without colour vision.
 */
export function NewFace({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        'grid size-10 shrink-0 place-items-center rounded-full border-[2.5px] border-dashed border-text-3 bg-surface text-text-3 [&_svg]:size-1/2',
        className,
      )}
    >
      <QuestionIcon />
    </span>
  );
}

export function UnsureFace({ className }: { className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={cn(
        'block size-10 shrink-0 rounded-full bg-[repeating-linear-gradient(135deg,var(--sig-unsure)_0_6px,color-mix(in_srgb,var(--sig-unsure)_70%,var(--c-text))_6px_8px)]',
        className,
      )}
    />
  );
}
