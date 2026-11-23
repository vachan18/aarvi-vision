import { forwardRef, type InputHTMLAttributes, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

/**
 * Accessible form fields: the label is bound to the input, the hint and error
 * are linked with aria-describedby, the input is marked aria-invalid, and the
 * error is announced (role="alert") when it appears. Each field takes an
 * explicit id so an ErrorSummary can link to it.
 */

interface FieldMessagesProps {
  id: string;
  hint?: ReactNode | undefined;
  error?: string | undefined;
}

function fieldDescribedBy({ id, hint, error }: FieldMessagesProps): string | undefined {
  const ids = [hint ? `${id}-hint` : null, error ? `${id}-error` : null].filter(Boolean);
  return ids.length ? ids.join(' ') : undefined;
}

function FieldMessages({ id, hint, error }: FieldMessagesProps) {
  return (
    <>
      {hint && (
        <p id={`${id}-hint`} className="text-sm text-text-2">
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} role="alert" className="text-sm font-medium text-danger">
          {error}
        </p>
      )}
    </>
  );
}

const inputClass =
  'h-11 w-full rounded-md border border-border-2 bg-sunken px-3 text-base text-text placeholder:text-text-3 aria-invalid:border-danger disabled:opacity-50';

interface TextFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id'> {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string | undefined;
  inputClassName?: string;
}

export const TextField = forwardRef<HTMLInputElement, TextFieldProps>(function TextField(
  { id, label, hint, error, required, className, inputClassName, ...props },
  ref,
) {
  return (
    <div className={cn('flex min-w-0 flex-col gap-1.5', className)}>
      <label htmlFor={id} className="text-sm font-medium text-text">
        {label}
        {required && (
          <>
            <span aria-hidden="true" className="ml-1 text-danger">
              *
            </span>
            <span className="sr-only"> (required)</span>
          </>
        )}
      </label>
      <input
        ref={ref}
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={fieldDescribedBy({ id, hint, error })}
        aria-required={required ? true : undefined}
        className={cn(
          inputClass,
          props.type === 'file' &&
            'h-auto py-2 file:mr-3 file:rounded file:border-0 file:bg-raised file:px-3 file:py-1.5 file:font-medium file:text-text',
          inputClassName,
        )}
        {...props}
      />
      <FieldMessages id={id} hint={hint} error={error} />
    </div>
  );
});

interface CheckboxFieldProps extends Omit<InputHTMLAttributes<HTMLInputElement>, 'id' | 'type'> {
  id: string;
  label: ReactNode;
  hint?: ReactNode;
  error?: string | undefined;
}

export const CheckboxField = forwardRef<HTMLInputElement, CheckboxFieldProps>(function CheckboxField(
  { id, label, hint, error, required, className, ...props },
  ref,
) {
  return (
    <div className={cn('flex flex-col gap-1.5', className)}>
      <div className="flex items-start gap-3">
        <input
          ref={ref}
          id={id}
          type="checkbox"
          aria-invalid={error ? true : undefined}
          aria-describedby={fieldDescribedBy({ id, hint, error })}
          aria-required={required ? true : undefined}
          className="mt-0.5 size-5 shrink-0 cursor-pointer accent-accent aria-invalid:outline-2 aria-invalid:outline-danger"
          {...props}
        />
        <label htmlFor={id} className="cursor-pointer text-base text-text">
          {label}
        </label>
      </div>
      <div className="flex flex-col gap-1 pl-8">
        <FieldMessages id={id} hint={hint} error={error} />
      </div>
    </div>
  );
});
