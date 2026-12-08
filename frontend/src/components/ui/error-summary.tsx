import { WarningCircleIcon } from '@phosphor-icons/react';
import { useEffect, useRef } from 'react';

export interface FieldProblem {
  /** id of the input (or the focusable control) to move to. */
  fieldId: string;
  message: string;
}

interface ErrorSummaryProps {
  title?: string;
  problems: readonly FieldProblem[];
  /** Change this (e.g. the submit count) to move focus to the summary again. */
  focusKey?: number;
}

/**
 * A list of what needs fixing, shown after a failed submit. It takes focus and
 * is announced, and each problem links to its field (the GOV.UK pattern).
 */
export function ErrorSummary({ title = 'There is a problem', problems, focusKey }: ErrorSummaryProps) {
  const ref = useRef<HTMLDivElement>(null);
  const visible = problems.length > 0;

  useEffect(() => {
    if (visible) ref.current?.focus();
  }, [visible, focusKey]);

  if (!visible) return null;

  return (
    <div
      ref={ref}
      tabIndex={-1}
      role="alert"
      aria-labelledby="error-summary-title"
      className="rounded-lg border-2 border-danger bg-danger-soft p-4 focus-visible:outline-offset-4"
    >
      <h2 id="error-summary-title" className="flex items-center gap-2 text-md font-semibold text-danger">
        <WarningCircleIcon aria-hidden="true" className="size-5" />
        {title}
      </h2>
      <ul className="mt-2 flex flex-col gap-1 pl-7">
        {problems.map((problem) => (
          <li key={`${problem.fieldId}:${problem.message}`}>
            <a
              href={`#${problem.fieldId}`}
              className="font-medium text-danger underline underline-offset-2"
              onClick={(event) => {
                const field = document.getElementById(problem.fieldId);
                if (!field) return;
                event.preventDefault();
                field.focus();
                field.scrollIntoView({ block: 'center' });
              }}
            >
              {problem.message}
            </a>
          </li>
        ))}
      </ul>
    </div>
  );
}
