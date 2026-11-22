import { useId, type InputHTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

interface SwitchProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'type' | 'role'> {
  label: ReactNode;
  description?: ReactNode;
}

/** An on/off switch: a native checkbox with role="switch", so keyboards and screen readers work as expected. */
export function Switch({ label, description, className, id, disabled, ...props }: SwitchProps) {
  const autoId = useId();
  const inputId = id ?? autoId;
  const descriptionId = `${inputId}-description`;
  return (
    <div className={cn('flex items-start gap-3', className)}>
      <input
        id={inputId}
        type="checkbox"
        role="switch"
        disabled={disabled}
        aria-describedby={description ? descriptionId : undefined}
        className={cn(
          'peer relative mt-0.5 h-6 w-11 shrink-0 cursor-pointer appearance-none rounded-full border border-border-2 bg-sunken transition-colors',
          'after:absolute after:top-0.5 after:left-0.5 after:size-[18px] after:rounded-full after:bg-text-3 after:transition-transform',
          'checked:border-accent checked:bg-accent checked:after:translate-x-5 checked:after:bg-text-inverse',
          'disabled:cursor-not-allowed disabled:opacity-50',
        )}
        {...props}
      />
      <span className="flex flex-col">
        <label
          htmlFor={inputId}
          className={cn('cursor-pointer text-base text-text', disabled && 'cursor-not-allowed opacity-60')}
        >
          {label}
        </label>
        {description && (
          <span id={descriptionId} className="text-sm text-text-2">
            {description}
          </span>
        )}
      </span>
    </div>
  );
}
