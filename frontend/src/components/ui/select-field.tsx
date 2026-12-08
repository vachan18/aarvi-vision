import { CaretDownIcon } from '@phosphor-icons/react';
import { useId, type SelectHTMLAttributes } from 'react';

import { cn } from '@/lib/cn';

interface SelectFieldProps extends SelectHTMLAttributes<HTMLSelectElement> {
  label: string;
  /** Hide the label visually but keep it for screen readers. */
  hideLabel?: boolean;
  options: readonly { value: string; label: string }[];
}

/** A labelled native <select>: the most robust choice for keyboards, screen readers and touch. */
export function SelectField({ label, hideLabel, options, className, id, ...props }: SelectFieldProps) {
  const autoId = useId();
  const selectId = id ?? autoId;
  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <label htmlFor={selectId} className={cn('text-sm font-medium text-text-2', hideLabel && 'sr-only')}>
        {label}
      </label>
      <div className="relative">
        <select
          id={selectId}
          className="h-10 w-full appearance-none truncate rounded-md border border-border-2 bg-sunken pr-9 pl-3 text-base text-text disabled:opacity-50"
          {...props}
        >
          {options.map((option) => (
            <option key={option.value} value={option.value}>
              {option.label}
            </option>
          ))}
        </select>
        <CaretDownIcon
          aria-hidden="true"
          className="pointer-events-none absolute top-1/2 right-3 size-4 -translate-y-1/2 text-text-3"
        />
      </div>
    </div>
  );
}
