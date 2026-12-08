import * as DialogPrimitive from '@radix-ui/react-dialog';
import { CaretDoubleLeftIcon, CaretDoubleRightIcon, XIcon } from '@phosphor-icons/react';
import { useRef, useState } from 'react';
import { Link, Outlet, useLocation } from 'react-router';

import { usePreferences } from '@/app/providers/PreferencesProvider';
import { findNavItem, findPage } from '@/app/router/navigation';
import { BrandMark } from '@/components/layout/BrandMark';
import { RouteAnnouncer } from '@/components/layout/RouteAnnouncer';
import { SidebarNav } from '@/components/layout/SidebarNav';
import { Topbar } from '@/components/layout/Topbar';
import { IconButton } from '@/components/ui/button';
import { DESKTOP_QUERY, useMediaQuery } from '@/hooks/useMediaQuery';
import { cn } from '@/lib/cn';

function Brand() {
  return (
    // The visible text is the accessible name (WCAG 2.5.3 Label in Name), so no aria-label.
    <Link to="/" className="flex min-w-0 items-center gap-3 rounded-md">
      <BrandMark className="size-9 shrink-0" />
      <span className="flex min-w-0 flex-col leading-tight">
        <span className="font-heading text-xl font-semibold tracking-tight text-text">AARVI</span>
        <span className="truncate text-sm font-semibold text-text-3">Assistive vision</span>
      </span>
    </Link>
  );
}

/**
 * Application shell. At 1024px and wider the sidebar is persistent and can
 * collapse to an icon rail (remembered with the classic key). Below that it is a
 * modal drawer built on Radix Dialog, which traps focus, closes on Escape,
 * locks page scroll and returns focus to the menu button.
 */
export function AppShell() {
  const location = useLocation();
  const isDesktop = useMediaQuery(DESKTOP_QUERY);
  const { preferences, setPreference } = usePreferences();
  const [drawerOpen, setDrawerOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement>(null);
  // Picking a page moves focus to its heading (RouteAnnouncer), not back to the menu button.
  const closingForNavigation = useRef(false);
  const collapsed = isDesktop && preferences.sidebarCollapsed;
  const pageTitle = findPage(location.pathname)?.title ?? 'Page not found';

  return (
    <div className="min-h-dvh bg-canvas text-text">
      <a
        href="#main"
        className="sr-only z-200 rounded-md bg-accent px-4 py-2 font-semibold text-on-accent focus:not-sr-only focus:fixed focus:top-3 focus:left-3"
      >
        Skip to main content
      </a>

      <div
        className={cn(
          'grid min-h-dvh',
          isDesktop && (collapsed ? 'grid-cols-[72px_minmax(0,1fr)]' : 'grid-cols-[264px_minmax(0,1fr)]'),
        )}
      >
        {isDesktop ? (
          <aside
            aria-label="Primary"
            className="sticky top-0 flex h-dvh flex-col border-r border-border bg-surface"
          >
            <div
              className={cn(
                'flex h-16 items-center border-b border-border',
                collapsed ? 'justify-center' : 'justify-between px-4',
              )}
            >
              {!collapsed && <Brand />}
              <IconButton
                label={collapsed ? 'Expand sidebar' : 'Collapse sidebar'}
                icon={collapsed ? <CaretDoubleRightIcon /> : <CaretDoubleLeftIcon />}
                onClick={() => {
                  setPreference('sidebarCollapsed', !collapsed);
                }}
              />
            </div>
            <SidebarNav collapsed={collapsed} />
          </aside>
        ) : (
          <DialogPrimitive.Root open={drawerOpen} onOpenChange={setDrawerOpen}>
            <DialogPrimitive.Portal>
              <DialogPrimitive.Overlay className="fixed inset-0 z-45 bg-scrim" />
              <DialogPrimitive.Content
                aria-describedby={undefined}
                onCloseAutoFocus={(event) => {
                  // Radix only restores focus to its own Trigger; the menu button lives in the top bar.
                  event.preventDefault();
                  if (closingForNavigation.current) closingForNavigation.current = false;
                  else menuButtonRef.current?.focus();
                }}
                className="fixed inset-y-0 left-0 z-50 flex w-[min(300px,86vw)] flex-col border-r border-border bg-surface shadow-2xl data-[state=open]:animate-[drawer-in_320ms_var(--ease-out)]"
              >
                <DialogPrimitive.Title className="sr-only">Navigation</DialogPrimitive.Title>
                <div className="flex h-16 items-center justify-between border-b border-border px-4">
                  <Brand />
                  <DialogPrimitive.Close asChild>
                    <IconButton label="Close navigation menu" icon={<XIcon />} />
                  </DialogPrimitive.Close>
                </div>
                <SidebarNav
                  onNavigate={(path) => {
                    // Same page: no route change, so focus goes back to the menu button as usual.
                    closingForNavigation.current = findNavItem(location.pathname)?.path !== path;
                    setDrawerOpen(false);
                  }}
                />
              </DialogPrimitive.Content>
            </DialogPrimitive.Portal>
          </DialogPrimitive.Root>
        )}

        <div className="flex min-w-0 flex-col">
          <Topbar
            pageTitle={pageTitle}
            {...(!isDesktop && {
              menuButtonRef,
              onOpenMenu: () => {
                setDrawerOpen(true);
              },
              menuOpen: drawerOpen,
            })}
          />
          <main id="main" tabIndex={-1} className="mx-auto w-full max-w-360 flex-1 px-4 py-6 md:px-8 md:py-8">
            <Outlet />
          </main>
          <footer className="border-t border-border px-4 py-4 text-sm text-text-3 md:px-8">
            AARVI · AI-powered assistive vision. Faces are processed by AARVI itself and never sent to a
            third-party service.
          </footer>
        </div>
      </div>

      <RouteAnnouncer title={pageTitle} />
    </div>
  );
}
