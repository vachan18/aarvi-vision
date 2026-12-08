import { useEffect, useId, useRef, useState, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

interface PopoverProps {
  /** Renders the trigger button; spread the props onto a <button>. */
  trigger: (props: {
    'aria-expanded': boolean;
    'aria-controls': string;
    onClick: () => void;
    ref: React.Ref<HTMLButtonElement>;
  }) => ReactNode;
  /** Accessible name of the panel. */
  label: string;
  children: (close: () => void) => ReactNode;
  align?: 'start' | 'end';
  className?: string;
}

/**
 * A non-modal disclosure panel for the top bar's menus (text size, notifications, account).
 * Escape and a click outside close it; Escape returns focus to the trigger.
 */
export function Popover({ trigger, label, children, align = 'end', className }: PopoverProps) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    if (!open) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setOpen(false);
        button.current?.focus();
      }
    };
    const onPointer = (event: PointerEvent) => {
      if (root.current && !root.current.contains(event.target as Node)) setOpen(false);
    };
    const onFocus = (event: FocusEvent) => {
      if (root.current && event.target instanceof Node && !root.current.contains(event.target))
        setOpen(false);
    };
    document.addEventListener('keydown', onKey);
    document.addEventListener('pointerdown', onPointer);
    document.addEventListener('focusin', onFocus);
    return () => {
      document.removeEventListener('keydown', onKey);
      document.removeEventListener('pointerdown', onPointer);
      document.removeEventListener('focusin', onFocus);
    };
  }, [open]);

  return (
    <div ref={root} className="relative">
      {trigger({
        'aria-expanded': open,
        'aria-controls': id,
        onClick: () => {
          setOpen((value) => !value);
        },
        ref: button,
      })}
      <div
        id={id}
        role="region"
        aria-label={label}
        hidden={!open}
        className={cn(
          'absolute top-[calc(100%+8px)] z-60 w-80 rounded-lg border border-border bg-surface p-2 shadow-float',
          align === 'end' ? 'right-0' : 'left-0',
          className,
        )}
      >
        {open &&
          children(() => {
            setOpen(false);
          })}
      </div>
    </div>
  );
}
