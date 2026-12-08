import {
  CaretRightIcon,
  KeyIcon,
  ListIcon,
  MoonIcon,
  ShieldCheckIcon,
  SignInIcon,
  SignOutIcon,
  SunIcon,
} from '@phosphor-icons/react';
import type { Ref } from 'react';
import { Link } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { usePreferences } from '@/app/providers/PreferencesProvider';
import { Badge } from '@/components/ui/badge';
import { Button, IconButton } from '@/components/ui/button';

interface TopbarProps {
  pageTitle: string;
  /** Mobile/tablet only: opens the navigation drawer. */
  onOpenMenu?: () => void;
  /** The drawer returns focus here when it closes. */
  menuButtonRef?: Ref<HTMLButtonElement>;
  menuOpen?: boolean;
}

export function Topbar({ pageTitle, onOpenMenu, menuButtonRef, menuOpen = false }: TopbarProps) {
  const { resolvedTheme, setPreference } = usePreferences();
  const { status, requestSignIn, signOut } = useAuth();
  const nextTheme = resolvedTheme === 'dark' ? 'light' : 'dark';

  return (
    <header className="sticky top-0 z-30 flex h-16 items-center gap-3 border-b border-border bg-canvas/90 px-4 backdrop-blur md:px-6">
      {onOpenMenu && (
        <IconButton
          ref={menuButtonRef}
          label="Open navigation menu"
          icon={<ListIcon />}
          aria-haspopup="dialog"
          aria-expanded={menuOpen}
          onClick={onOpenMenu}
        />
      )}

      <nav aria-label="Breadcrumb" className="min-w-0 flex-1">
        <ol className="flex items-center gap-1.5 text-sm">
          <li className="hidden sm:block">
            <Link to="/" className="text-text-2 hover:text-text">
              AARVI
            </Link>
          </li>
          <li aria-hidden="true" className="hidden text-text-3 sm:block">
            <CaretRightIcon className="size-4" />
          </li>
          <li className="truncate font-medium text-text" aria-current="page">
            {pageTitle}
          </li>
        </ol>
      </nav>

      <div className="flex items-center gap-2">
        <Badge tone="success" className="hidden md:inline-flex">
          <span aria-hidden="true" className="size-1.5 rounded-full bg-success" />
          Private processing
        </Badge>

        {status?.api_key_required && !status.api_authenticated && (
          <Button variant="ghost" size="sm" onClick={() => void requestSignIn('key')}>
            <KeyIcon aria-hidden="true" />
            <span>Enter API key</span>
          </Button>
        )}

        {status?.admin_protection_enabled &&
          (status.is_admin ? (
            <>
              <Badge tone="accent" className="hidden sm:inline-flex">
                <ShieldCheckIcon aria-hidden="true" />
                Admin
              </Badge>
              <Button variant="ghost" size="sm" onClick={() => void signOut()}>
                <SignOutIcon aria-hidden="true" />
                <span>Sign out</span>
              </Button>
            </>
          ) : (
            <Button variant="ghost" size="sm" onClick={() => void requestSignIn()}>
              <SignInIcon aria-hidden="true" />
              <span>Admin sign-in</span>
            </Button>
          ))}

        {/* The label names the action; no aria-pressed, since the label already changes (#139). */}
        <IconButton
          label={`Switch to ${nextTheme === 'dark' ? 'Night' : 'Day'} theme`}
          icon={resolvedTheme === 'dark' ? <SunIcon /> : <MoonIcon />}
          onClick={() => {
            setPreference('theme', nextTheme);
          }}
        />
      </div>
    </header>
  );
}
