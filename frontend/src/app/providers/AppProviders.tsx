import { IconContext, type IconProps } from '@phosphor-icons/react';
import * as TooltipPrimitive from '@radix-ui/react-tooltip';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { MotionConfig } from 'motion/react';
import { useState, type ReactNode } from 'react';

import { readCspNonce } from '@/lib/nonce';
import { retryDelay, shouldRetry } from '@/services/api/client';

import { AuthProvider } from './AuthProvider';
import { PreferencesProvider, usePreferences } from './PreferencesProvider';
import { ToastProvider } from './ToastProvider';

/** Phosphor bold for every icon; icons are decorative because a word always sits beside them. */
const ICON_DEFAULTS: IconProps = { weight: 'bold', 'aria-hidden': true };

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: shouldRetry,
        retryDelay,
        staleTime: 15_000,
        refetchOnWindowFocus: true,
      },
      mutations: { retry: false },
    },
  });
}

/** Motion honours both the OS setting and AARVI's own "Reduce motion" option. */
function MotionPreferences({ children }: { children: ReactNode }) {
  const { reducedMotion } = usePreferences();
  return (
    <MotionConfig reducedMotion={reducedMotion ? 'always' : 'never'} nonce={readCspNonce()}>
      {children}
    </MotionConfig>
  );
}

export function AppProviders({ children, queryClient }: { children: ReactNode; queryClient?: QueryClient }) {
  const [client] = useState(() => queryClient ?? createQueryClient());
  return (
    <QueryClientProvider client={client}>
      <IconContext.Provider value={ICON_DEFAULTS}>
        <PreferencesProvider>
          <MotionPreferences>
            <TooltipPrimitive.Provider delayDuration={300}>
              <ToastProvider>
                <AuthProvider>{children}</AuthProvider>
              </ToastProvider>
            </TooltipPrimitive.Provider>
          </MotionPreferences>
        </PreferencesProvider>
      </IconContext.Provider>
    </QueryClientProvider>
  );
}
