import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  createContext,
  lazy,
  Suspense,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from 'react';

import { ApiError, setAdminPrompt } from '@/services/api/client';
import { api, queryKeys } from '@/services/api/endpoints';
import type { AuthStatus } from '@/services/api/schemas';

import { useToast } from './ToastProvider';

interface AuthContextValue {
  status: AuthStatus | undefined;
  isLoading: boolean;
  /** Opens the passcode dialog. Resolves true once signed in, false if cancelled. */
  requestSignIn: () => Promise<boolean>;
  signOut: () => Promise<void>;
}

// The sign-in form (react-hook-form) loads the first time it is needed.
const PasscodeDialog = lazy(async () => ({
  default: (await import('@/components/auth/PasscodeDialog')).PasscodeDialog,
}));

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Admin session state. There are no user accounts: an optional admin passcode
 * guards actions that change or export data. The session lives in the HttpOnly
 * admin_session cookie set by Flask; the browser never stores the token.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dialogUsed, setDialogUsed] = useState(false);
  const pending = useRef<((signedIn: boolean) => void) | null>(null);

  const statusQuery = useQuery({
    queryKey: queryKeys.authStatus,
    queryFn: ({ signal }) => api.authStatus(signal),
    staleTime: 30_000,
  });

  const settle = useCallback((signedIn: boolean) => {
    pending.current?.(signedIn);
    pending.current = null;
  }, []);

  const requestSignIn = useCallback(() => {
    // Only one prompt at a time; a second caller waits for the same answer.
    const existing = pending.current;
    return new Promise<boolean>((resolve) => {
      pending.current = (signedIn) => {
        existing?.(signedIn);
        resolve(signedIn);
      };
      setDialogUsed(true);
      setDialogOpen(true);
    });
  }, []);

  useEffect(() => setAdminPrompt(requestSignIn), [requestSignIn]);

  const login = useMutation({
    mutationFn: (passcode: string) => api.login(passcode),
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: queryKeys.authStatus });
    },
  });

  const logout = useMutation({
    mutationFn: () => api.logout(),
    onSuccess: async () => {
      await queryClient.invalidateQueries();
      notify('Signed out. Admin actions will ask for the passcode again.', 'success');
    },
    onError: (error) => {
      notify(error instanceof ApiError ? error.message : 'Sign-out failed.', 'error');
    },
  });

  const submitPasscode = useCallback(
    async (passcode: string) => {
      try {
        await login.mutateAsync(passcode);
      } catch (error) {
        if (error instanceof ApiError && error.status === 401)
          throw new Error('That passcode is not correct.');
        if (error instanceof ApiError && error.isRateLimited) {
          throw new Error('Too many attempts. Wait a minute, then try again.');
        }
        throw error instanceof ApiError ? new Error(error.message) : new Error('Sign-in failed.');
      }
      setDialogOpen(false);
      notify('Signed in as admin.', 'success');
      settle(true);
    },
    [login, notify, settle],
  );

  const onOpenChange = useCallback(
    (open: boolean) => {
      setDialogOpen(open);
      if (!open) settle(false);
    },
    [settle],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status: statusQuery.data,
      isLoading: statusQuery.isPending,
      requestSignIn,
      signOut: async () => {
        try {
          await logout.mutateAsync();
        } catch {
          /* already reported with a toast in onError */
        }
      },
    }),
    [statusQuery.data, statusQuery.isPending, requestSignIn, logout],
  );

  return (
    <AuthContext.Provider value={value}>
      {children}
      {dialogUsed && (
        <Suspense fallback={null}>
          <PasscodeDialog open={dialogOpen} onOpenChange={onOpenChange} onSubmit={submitPasscode} />
        </Suspense>
      )}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside <AuthProvider>');
  return context;
}
