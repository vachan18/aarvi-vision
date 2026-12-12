import {
  BellIcon,
  CaretDownIcon,
  CheckIcon,
  KeyIcon,
  MagnifyingGlassIcon,
  MoonIcon,
  ScanIcon,
  SignInIcon,
  SignOutIcon,
  SunIcon,
  TextAaIcon,
  UserGearIcon,
} from '@phosphor-icons/react';
import { Link } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { usePreferences } from '@/app/providers/PreferencesProvider';
import { TABS, type TabId } from '@/app/router/navigation';
import { Popover } from '@/components/ui/popover';
import { useNeedsYou } from '@/hooks/useNeedsYou';
import { cn } from '@/lib/cn';
import type { TextSize } from '@/lib/preferences';

import { BrandMark } from './BrandMark';

const iconButton =
  'relative inline-grid size-12 shrink-0 place-items-center rounded-md text-text-2 transition-colors hover:bg-hover hover:text-text [&_svg]:size-6';

export function Brand({ compact = false }: { compact?: boolean }) {
  return (
    // The visible word is the link's name (WCAG 2.5.3); the mark is decorative.
    <Link to="/" className="flex shrink-0 items-center gap-2.5 rounded-md">
      <BrandMark className={compact ? 'size-8' : 'size-9'} />
      <span className="font-heading text-xl font-extrabold tracking-tight text-text sm:tracking-[0.14em]">
        AARVI
      </span>
    </Link>
  );
}

export function TabLinks({ current }: { current: TabId | null }) {
  return (
    <nav aria-label="Main" className="flex gap-1">
      {TABS.map((tab) => {
        const Icon = tab.icon;
        const active = tab.id === current;
        return (
          // Link, not NavLink: a tab is current for all its pages (People for /person/7), which only
          // the page table knows; NavLink would override aria-current with its own URL match.
          <Link
            key={tab.id}
            to={tab.path}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'flex h-12 min-w-12 items-center justify-center gap-2 rounded-md px-3 font-medium transition-colors lg:px-3.5',
              active ? 'bg-text text-surface' : 'text-text-2 hover:bg-hover hover:text-text',
            )}
          >
            <Icon weight={active ? 'fill' : 'bold'} className="size-5" />
            {/* Icons only on small tablets, where four labelled tabs do not fit beside the tools. */}
            <span className="sr-only lg:not-sr-only lg:whitespace-nowrap">{tab.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

export function SearchButton({ onOpen }: { onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={onOpen}
      aria-keyshortcuts="Control+K Meta+K"
      className="flex h-12 min-w-12 items-center gap-2.5 rounded-md border border-border-2 bg-subtle px-3.5 text-text-3 transition-colors hover:border-border-3 hover:text-text xl:w-52"
    >
      <MagnifyingGlassIcon className="size-5 shrink-0" />
      <span className="sr-only xl:not-sr-only xl:whitespace-nowrap">Search</span>
      <kbd className="ml-auto hidden rounded-xs border border-border-2 bg-surface px-1.5 text-xs font-semibold text-text-2 xl:inline">
        Ctrl K
      </kbd>
    </button>
  );
}

const TEXT_SIZES: { value: TextSize; label: string }[] = [
  { value: 'default', label: 'Standard' },
  { value: 'large', label: 'Large' },
  { value: 'larger', label: 'Largest' },
];

export function TextSizeMenu() {
  const { preferences, setPreference } = usePreferences();
  return (
    <Popover
      label="Text size"
      className="w-72"
      trigger={(props) => (
        <button type="button" className={iconButton} aria-label="Text size" title="Text size" {...props}>
          <TextAaIcon />
        </button>
      )}
    >
      {() => (
        <div className="p-2">
          <p className="mb-2 font-semibold text-text">Text size</p>
          <div className="flex flex-col gap-1">
            {TEXT_SIZES.map((size) => {
              const on = preferences.textSize === size.value;
              return (
                <button
                  key={size.value}
                  type="button"
                  aria-pressed={on}
                  onClick={() => {
                    setPreference('textSize', size.value);
                  }}
                  className={cn(
                    'flex h-12 items-center justify-between rounded-sm px-3 text-left font-semibold',
                    on ? 'bg-text text-surface' : 'text-text hover:bg-hover',
                  )}
                >
                  {size.label}
                  {on && <CheckIcon className="size-5" />}
                </button>
              );
            })}
          </div>
          <p className="mt-2 px-1 text-sm text-text-2">Everything grows, including buttons.</p>
        </div>
      )}
    </Popover>
  );
}

export function NeedsYouMenu() {
  const { needs } = useNeedsYou();
  const count = needs.length;
  return (
    <Popover
      label="Needs you"
      className="w-[min(24rem,calc(100vw-2rem))]"
      trigger={(props) => (
        <button
          type="button"
          className={iconButton}
          aria-label={count ? `Needs you, ${count} item${count === 1 ? '' : 's'}` : 'Needs you, nothing new'}
          {...props}
        >
          <BellIcon />
          {count > 0 && (
            <span
              aria-hidden="true"
              className="absolute top-1.5 right-1.5 grid h-5 min-w-5 place-items-center rounded-full bg-danger px-1 text-xs font-bold text-text-inverse"
            >
              {count}
            </span>
          )}
        </button>
      )}
    >
      {(close) => (
        <div className="p-2">
          <p className="mb-1 font-semibold text-text">Needs you</p>
          {count === 0 ? (
            <p className="py-3 text-text-2">Nothing needs you right now.</p>
          ) : (
            <ul className="flex flex-col">
              {needs.map((need) => (
                <li key={need.id} className="border-b border-border py-2.5 last:border-0">
                  <p className="font-semibold text-text">{need.title}</p>
                  <p className="text-sm text-text-2">{need.detail}</p>
                  <Link
                    to={need.to}
                    onClick={close}
                    className="mt-1 inline-flex min-h-12 items-center font-bold text-accent-text underline underline-offset-4"
                  >
                    {need.action}
                    <span className="sr-only">: {need.title}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </Popover>
  );
}

export function CarerMenu() {
  const { status, requestSignIn, signOut } = useAuth();
  const { resolvedTheme, setPreference } = usePreferences();
  const protectedMode = status?.admin_protection_enabled ?? false;
  const signedIn = Boolean(status?.is_admin);
  const needsKey = Boolean(status?.api_key_required && !status.api_authenticated);
  const state = needsKey
    ? protectedMode
      ? 'Not signed in'
      : 'Needs the API key'
    : !protectedMode
      ? 'No passcode set'
      : signedIn
        ? 'Signed in'
        : 'Not signed in';

  const row =
    'flex h-12 w-full items-center gap-3 rounded-sm px-3 text-left font-semibold text-text hover:bg-hover [&_svg]:size-5';
  return (
    <Popover
      label="Carer"
      className="w-72"
      trigger={(props) => (
        <button
          type="button"
          className="flex h-12 shrink-0 items-center gap-2.5 rounded-md border border-border px-1.5 pr-2.5 hover:bg-hover"
          {...props}
        >
          <span className="grid size-9 place-items-center rounded-sm bg-accent-soft text-accent-text">
            <UserGearIcon className="size-5" />
          </span>
          <span className="hidden text-left leading-tight whitespace-nowrap 2xl:block">
            <span className="block font-semibold text-text">Carer</span>
            <span className="block text-xs text-text-3">{state}</span>
          </span>
          <span className="sr-only 2xl:hidden">Carer, {state}</span>
          <CaretDownIcon className="size-4 text-text-3" />
        </button>
      )}
    >
      {(close) => (
        <div className="flex flex-col gap-1 p-1">
          <p className="px-3 pt-1 pb-2 text-sm text-text-2">
            {protectedMode
              ? 'The carer passcode protects people, history and settings.'
              : 'No carer passcode is set on this server.'}
          </p>
          {needsKey && !protectedMode && (
            <button
              type="button"
              className={row}
              onClick={() => {
                close();
                void requestSignIn('key');
              }}
            >
              <KeyIcon />
              Enter API key
            </button>
          )}
          {protectedMode && needsKey && (
            <button
              type="button"
              className={row}
              onClick={() => {
                close();
                void requestSignIn('key');
              }}
            >
              <SignInIcon />
              Sign in
            </button>
          )}
          {protectedMode &&
            !needsKey &&
            (signedIn ? (
              <button
                type="button"
                className={row}
                onClick={() => {
                  close();
                  void signOut();
                }}
              >
                <SignOutIcon />
                Sign out
              </button>
            ) : (
              <button
                type="button"
                className={row}
                onClick={() => {
                  close();
                  void requestSignIn();
                }}
              >
                <SignInIcon />
                Admin sign-in
              </button>
            ))}
          <button
            type="button"
            className={row}
            onClick={() => {
              setPreference('theme', resolvedTheme === 'dark' ? 'light' : 'dark');
            }}
          >
            {resolvedTheme === 'dark' ? <SunIcon /> : <MoonIcon />}
            {`Switch to ${resolvedTheme === 'dark' ? 'Day' : 'Night'} theme`}
          </button>
        </div>
      )}
    </Popover>
  );
}

export function WhoIsHereLink({ compact = false }: { compact?: boolean }) {
  return (
    <Link
      to="/live"
      className={cn(
        'inline-flex h-12 shrink-0 items-center gap-2 rounded-md bg-accent px-4 font-bold whitespace-nowrap text-on-accent shadow-[inset_0_-2px_0_rgba(0,0,0,0.12)] hover:bg-accent-hover [&_svg]:size-5',
      )}
    >
      <ScanIcon />
      <span className={cn(compact && 'sr-only lg:not-sr-only lg:whitespace-nowrap')}>Who&apos;s here</span>
    </Link>
  );
}

/** The Care top bar (Signature shell, #191). Tabs move to the bottom bar on phones. */
export function TopBar({ current, onOpenSearch }: { current: TabId | null; onOpenSearch: () => void }) {
  return (
    <header className="sticky top-0 z-30 border-b border-border bg-surface/95 backdrop-blur">
      <div className="mx-auto flex h-18 max-w-[90rem] items-center gap-2 px-3 sm:gap-3 sm:px-5 lg:px-7">
        <Brand />
        <div className="ml-2 hidden md:block lg:ml-4">
          <TabLinks current={current} />
        </div>
        <div className="ml-auto flex items-center gap-1 sm:gap-2">
          <SearchButton onOpen={onOpenSearch} />
          <TextSizeMenu />
          <NeedsYouMenu />
          <CarerMenu />
          <span className="hidden md:block">
            <WhoIsHereLink compact />
          </span>
        </div>
      </div>
    </header>
  );
}

/** Phone navigation: the four tabs, with Who's here raised in the middle. */
export function BottomTabs({ current }: { current: TabId | null }) {
  const [home, people, activity, settings] = TABS;
  const tab = (item: (typeof TABS)[number] | undefined) => {
    if (!item) return null;
    const Icon = item.icon;
    const active = item.id === current;
    return (
      <Link
        to={item.path}
        aria-current={active ? 'page' : undefined}
        className={cn(
          'flex min-h-14 flex-1 flex-col items-center justify-center gap-0.5 rounded-md text-xs font-semibold',
          active ? 'text-text' : 'text-text-3',
        )}
      >
        <Icon weight={active ? 'fill' : 'bold'} className="size-6" />
        {item.label}
      </Link>
    );
  };
  return (
    // Shown instead of the top tabs on phones; a distinct name keeps the landmarks unique.
    <nav
      aria-label="Tabs"
      className="fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 px-2 pt-1 pb-[max(4px,env(safe-area-inset-bottom))] backdrop-blur md:hidden"
    >
      <div className="mx-auto flex max-w-lg items-end gap-1">
        {tab(home)}
        {tab(people)}
        <Link
          to="/live"
          className="-mt-5 flex min-h-16 flex-1 flex-col items-center justify-center gap-0.5 rounded-lg bg-accent text-xs font-bold text-on-accent shadow-raised"
        >
          <ScanIcon className="size-7" />
          Who&apos;s here
        </Link>
        {tab(activity)}
        {tab(settings)}
      </div>
    </nav>
  );
}
