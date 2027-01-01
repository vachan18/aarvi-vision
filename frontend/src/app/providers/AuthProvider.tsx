import { useMutation, useQuery, useQueryClient, type Query } from '@tanstack/react-query';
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

import { activityKeys } from '@/services/api/activity';
import {
  ApiError,
  setAdminPrompt,
  setBackupWarning,
  type BackupWarning,
  type SignInKind,
} from '@/services/api/client';
import { api, queryKeys } from '@/services/api/endpoints';
import { peopleKeys } from '@/services/api/people';
import type { AuthStatus } from '@/services/api/schemas';
import type { PasscodeDialogKind } from '@/components/auth/PasscodeDialog';

import { useToast } from './ToastProvider';

const BACKUP_WARNINGS: Record<BackupWarning, string> = {
  pending: 'This change is not yet backed up. It could be undone if the server restarts.',
  partial:
    'Some people agreed to the older consent text, so they are not backed up. Register them again with their consent.',
};

/** Cached data only an admin may read: names, photos, history, presence, suggestions ([I6] #211). */
const ADMIN_DATA_KEYS: readonly (readonly unknown[])[] = [
  peopleKeys.all,
  ['activity', 'history'],
  activityKeys.presence,
  ['suggestions'],
];

function isAdminData(query: Query): boolean {
  return ADMIN_DATA_KEYS.some((prefix) => prefix.every((part, i) => query.queryKey[i] === part));
}

function isAuthStatus(query: Query): boolean {
  return queryKeys.authStatus.every((part, i) => query.queryKey[i] === part);
}

interface AuthContextValue {
  status: AuthStatus | undefined;
  isLoading: boolean;
  /**
   * True once the server will return names, face photos, history and suggestions:
   * the user is an admin, or admin protection is off. False while status loads.
   * Gate those queries on it, so signed-out users never get a passcode dialog ([I6] #211).
   */
  canSeeAdminData: boolean;
  /** Opens the sign-in dialog (admin passcode by default). Resolves true once signed in, false if cancelled. */
  requestSignIn: (kind?: SignInKind) => Promise<boolean>;
  signOut: () => Promise<void>;
}

const SIGNED_IN: Record<PasscodeDialogKind, string> = {
  admin: 'Signed in as admin.',
  entry: 'Signed in.',
  key: 'Signed in with the API key.',
};

// The sign-in form (react-hook-form) loads the first time it is needed.
const PasscodeDialog = lazy(async () => ({
  default: (await import('@/components/auth/PasscodeDialog')).PasscodeDialog,
}));

const AuthContext = createContext<AuthContextValue | null>(null);

/**
 * Session state. There are no user accounts: an optional admin passcode guards
 * actions that change or export data, and an optional API key guards the whole
 * API. Both sign-ins set Flask's signed, HttpOnly session cookie ([H6] #80); the
 * browser never sees a token and never stores the key.
 */
export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [dialogOpen, setDialogOpen] = useState(false);
  const [dialogUsed, setDialogUsed] = useState(false);
  const [dialogKind, setDialogKind] = useState<SignInKind>('admin');
  const keyPromptShown = useRef(false);
  // Set when the user cancels the API-key prompt: later 401s then fail quietly
  // instead of reopening it; the top bar's "Enter API key" button still works.
  const keyDismissed = useRef(false);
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

  const requestSignIn = useCallback((kind: SignInKind = 'admin') => {
    // Only one prompt at a time; a second caller waits for the same answer.
    const existing = pending.current;
    return new Promise<boolean>((resolve) => {
      pending.current = (signedIn) => {
        existing?.(signedIn);
        resolve(signedIn);
      };
      if (!existing) setDialogKind(kind);
      setDialogUsed(true);
      setDialogOpen(true);
    });
  }, []);

  useEffect(
    () =>
      setAdminPrompt((kind) =>
        kind === 'key' && keyDismissed.current ? Promise.resolve(false) : requestSignIn(kind),
      ),
    [requestSignIn],
  );

  useEffect(
    () =>
      setBackupWarning((warning) => {
        notify(BACKUP_WARNINGS[warning], 'error');
      }),
    [notify],
  );

  // Ask for the API key once per page load when the server needs it and this
  // browser has no key session. Cancelling leaves the page's 401 errors visible.
  const needsKey = statusQuery.data?.api_key_required === true && !statusQuery.data.api_authenticated;
  useEffect(() => {
    if (!needsKey || keyPromptShown.current) return;
    keyPromptShown.current = true;
    void requestSignIn('key');
  }, [needsKey, requestSignIn]);

  // With a carer passcode set, the passcode is the browser's way in: it also grants
  // API access for longer than the admin rights (#236). The key stays for scripts.
  const dialogVariant: PasscodeDialogKind =
    dialogKind === 'key' && statusQuery.data?.admin_protection_enabled === true ? 'entry' : dialogKind;

  const login = useMutation({
    mutationFn: ({ variant, secret }: { variant: PasscodeDialogKind; secret: string }) =>
      variant === 'key' ? api.apiKeyLogin(secret) : api.login(secret),
    onSuccess: async (_data, { variant }) => {
      // A key or entry sign-in unlocks every query that failed with 401; refetch them all.
      await queryClient.invalidateQueries(variant === 'admin' ? { queryKey: queryKeys.authStatus } : {});
    },
  });

  const logout = useMutation({
    mutationFn: () => api.logout(),
    onSuccess: async () => {
      // Learn the new status before anything refetches: admin-only queries are then
      // disabled instead of answering 403 with a passcode prompt. Their cached data
      // is dropped, so names and faces do not linger after sign-out ([I6] #211).
      await queryClient.refetchQueries({ queryKey: queryKeys.authStatus });
      queryClient.removeQueries({ predicate: isAdminData });
      await queryClient.invalidateQueries({
        predicate: (query) => !isAdminData(query) && !isAuthStatus(query),
      });
      notify('Signed out. Admin actions will ask for the passcode again.', 'success');
    },
    onError: (error) => {
      notify(error instanceof ApiError ? error.message : 'Sign-out failed.', 'error');
    },
  });

  const submitPasscode = useCallback(
    async (secret: string) => {
      const kind = dialogKind;
      const variant = dialogVariant;
      try {
        await login.mutateAsync({ variant, secret });
      } catch (error) {
        if (error instanceof ApiError && error.status === 401)
          throw new Error(
            variant === 'key' ? 'That API key is not correct.' : 'That passcode is not correct.',
          );
        if (error instanceof ApiError && error.isRateLimited) {
          throw new Error('Too many attempts. Wait a minute, then try again.');
        }
        throw error instanceof ApiError ? new Error(error.message) : new Error('Sign-in failed.');
      }
      if (kind === 'key') keyDismissed.current = false;
      setDialogOpen(false);
      notify(SIGNED_IN[variant], 'success');
      settle(true);
    },
    [dialogKind, dialogVariant, login, notify, settle],
  );

  const onOpenChange = useCallback(
    (open: boolean) => {
      setDialogOpen(open);
      if (open) return;
      if (dialogKind === 'key') keyDismissed.current = true;
      settle(false);
    },
    [dialogKind, settle],
  );

  const value = useMemo<AuthContextValue>(
    () => ({
      status: statusQuery.data,
      isLoading: statusQuery.isPending,
      canSeeAdminData: Boolean(
        statusQuery.data && (statusQuery.data.is_admin || !statusQuery.data.admin_protection_enabled),
      ),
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
          <PasscodeDialog
            open={dialogOpen}
            kind={dialogVariant}
            onOpenChange={onOpenChange}
            onSubmit={submitPasscode}
          />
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
