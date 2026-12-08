import * as DialogPrimitive from '@radix-ui/react-dialog';
import { XIcon } from '@phosphor-icons/react';
import type { ReactNode } from 'react';

import { cn } from '@/lib/cn';

import { IconButton } from './button';

/**
 * Accessible modal dialog on Radix: focus is trapped, Escape closes, focus
 * returns to the trigger, and the page behind is inert and scroll-locked.
 */
export const Dialog = DialogPrimitive.Root;
export const DialogTrigger = DialogPrimitive.Trigger;
export const DialogClose = DialogPrimitive.Close;

interface DialogContentProps {
  title: ReactNode;
  description?: ReactNode;
  children: ReactNode;
  className?: string;
  onOpenAutoFocus?: (event: Event) => void;
}

export function DialogContent({
  title,
  description,
  children,
  className,
  onOpenAutoFocus,
}: DialogContentProps) {
  return (
    <DialogPrimitive.Portal>
      <DialogPrimitive.Overlay className="fixed inset-0 z-100 bg-scrim data-[state=open]:animate-[fade-in_200ms_ease-out]" />
      <DialogPrimitive.Content
        {...(onOpenAutoFocus && { onOpenAutoFocus })}
        {...(description === undefined && { 'aria-describedby': undefined })}
        className={cn(
          'fixed top-1/2 left-1/2 z-100 w-[min(28rem,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2',
          'rounded-xl border border-border-2 bg-raised p-6 shadow-2xl',
          'data-[state=open]:animate-[modal-in_200ms_var(--ease-out)]',
          className,
        )}
      >
        <div className="mb-4 flex items-start justify-between gap-4">
          <div>
            <DialogPrimitive.Title className="text-xl font-semibold text-text">{title}</DialogPrimitive.Title>
            {description && (
              <DialogPrimitive.Description className="mt-1 text-sm text-text-2">
                {description}
              </DialogPrimitive.Description>
            )}
          </div>
          <DialogPrimitive.Close asChild>
            <IconButton label="Close dialog" icon={<XIcon />} className="-mt-1 -mr-2" />
          </DialogPrimitive.Close>
        </div>
        {children}
      </DialogPrimitive.Content>
    </DialogPrimitive.Portal>
  );
}
