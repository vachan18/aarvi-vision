import { CheckCircleIcon, InfoIcon, WarningCircleIcon, XIcon } from '@phosphor-icons/react';
import { AnimatePresence, motion } from 'motion/react';
import { createContext, useCallback, useContext, useMemo, useRef, useState, type ReactNode } from 'react';

import { cn } from '@/lib/cn';

type ToastTone = 'success' | 'error' | 'info';

interface Toast {
  id: number;
  tone: ToastTone;
  message: string;
}

interface ToastContextValue {
  notify: (message: string, tone?: ToastTone) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const TOAST_MS = 6000;
const ICONS = { success: CheckCircleIcon, error: WarningCircleIcon, info: InfoIcon } as const;

/**
 * Short status messages. Two live regions keep announcements reliable: errors
 * are assertive, everything else polite. Errors stay until dismissed.
 */
export function ToastProvider({ children }: { children: ReactNode }) {
  const [toasts, setToasts] = useState<Toast[]>([]);
  const nextId = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((list) => list.filter((toast) => toast.id !== id));
  }, []);

  const notify = useCallback(
    (message: string, tone: ToastTone = 'info') => {
      const id = nextId.current++;
      setToasts((list) => {
        // Errors stay until dismissed, so a repeated one replaces itself.
        const others = list.filter((t) => t.tone !== 'error' || t.message !== message);
        return [...others.slice(-3), { id, tone, message }];
      });
      if (tone !== 'error')
        window.setTimeout(() => {
          dismiss(id);
        }, TOAST_MS);
    },
    [dismiss],
  );

  const value = useMemo(() => ({ notify }), [notify]);

  const render = (list: Toast[]) => (
    <AnimatePresence initial={false}>
      {list.map((toast) => {
        const Icon = ICONS[toast.tone];
        return (
          <motion.div
            key={toast.id}
            layout
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: 8 }}
            transition={{ duration: 0.2, ease: [0.16, 1, 0.3, 1] }}
            className={cn(
              'pointer-events-auto flex items-start gap-3 rounded-lg border bg-overlay p-3 pr-2 shadow-xl',
              toast.tone === 'error' ? 'border-danger' : 'border-border-2',
            )}
          >
            <Icon
              aria-hidden="true"
              className={cn(
                'mt-0.5 size-5 shrink-0',
                toast.tone === 'success' && 'text-success',
                toast.tone === 'error' && 'text-danger',
                toast.tone === 'info' && 'text-info',
              )}
            />
            <p className="min-w-0 flex-1 text-base text-text">{toast.message}</p>
            <button
              type="button"
              onClick={() => {
                dismiss(toast.id);
              }}
              className="rounded-sm p-1 text-text-2 hover:bg-hover hover:text-text"
              aria-label="Dismiss notification"
            >
              <XIcon aria-hidden="true" className="size-4" />
            </button>
          </motion.div>
        );
      })}
    </AnimatePresence>
  );

  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed right-4 bottom-4 z-120 flex w-[min(24rem,calc(100vw-2rem))] flex-col gap-2">
        <div role="status" aria-live="polite" className="flex flex-col gap-2">
          {render(toasts.filter((toast) => toast.tone !== 'error'))}
        </div>
        <div role="alert" aria-live="assertive" className="flex flex-col gap-2">
          {render(toasts.filter((toast) => toast.tone === 'error'))}
        </div>
      </div>
    </ToastContext.Provider>
  );
}

export function useToast(): ToastContextValue {
  const context = useContext(ToastContext);
  if (!context) throw new Error('useToast must be used inside <ToastProvider>');
  return context;
}
