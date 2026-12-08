import { useId } from 'react';

import { cn } from '@/lib/cn';

interface SegmentedProps<T extends string> {
  /** The group's accessible name; shown when `hideLabel` is false. */
  label: string;
  value: T;
  options: readonly { value: T; label: string }[];
  onChange: (value: T) => void;
  className?: string;
}

/**
 * A single choice shown as a row of segments (Comfort settings, Insights range). Built on native
 * radio buttons, so arrow keys move the choice and screen readers announce "1 of 3".
 */
export function Segmented<T extends string>({
  label,
  value,
  options,
  onChange,
  className,
}: SegmentedProps<T>) {
  const name = useId();
  return (
    <div
      role="radiogroup"
      aria-label={label}
      className={cn('inline-flex flex-wrap gap-1 rounded-md border border-border bg-subtle p-1', className)}
    >
      {options.map((option) => {
        const checked = option.value === value;
        return (
          <label
            key={option.value}
            className={cn(
              'relative flex min-h-11 cursor-pointer items-center rounded-sm px-3.5 font-semibold transition-colors has-focus-visible:outline-3 has-focus-visible:outline-offset-2 has-focus-visible:outline-(--c-focus)',
              checked ? 'bg-text text-surface' : 'text-text-2 hover:bg-hover hover:text-text',
            )}
          >
            <input
              type="radio"
              name={name}
              value={option.value}
              checked={checked}
              onChange={() => {
                onChange(option.value);
              }}
              className="sr-only"
            />
            {option.label}
          </label>
        );
      })}
    </div>
  );
}
