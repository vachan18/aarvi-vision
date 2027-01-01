import { useCallback, useState } from 'react';
import { NavLink, Outlet, useLocation } from 'react-router';

import { useAuth } from '@/app/providers/AuthProvider';
import { findPage, pageByPath, SECTION_PAGES, type TabId } from '@/app/router/navigation';
import { RouteAnnouncer } from '@/components/layout/RouteAnnouncer';
import { SearchDialog } from '@/components/layout/SearchDialog';
import { BottomTabs, TopBar } from '@/components/layout/TopBar';
import { useSearchShortcut } from '@/hooks/useSearchShortcut';
import { cn } from '@/lib/cn';

/** Activity and Settings have sub-pages, shown as a row of tabs above the page heading. */
function SectionTabs({ tab, path }: { tab: TabId; path: string }) {
  const pages = SECTION_PAGES[tab];
  if (!pages) return null;
  return (
    <nav aria-label={tab === 'activity' ? 'Activity' : 'Settings'} className="mb-6 flex flex-wrap gap-1.5">
      {pages.map((pagePath) => {
        const page = pageByPath(pagePath);
        const active = pagePath === path;
        return (
          <NavLink
            key={pagePath}
            to={pagePath}
            aria-current={active ? 'page' : undefined}
            className={cn(
              'flex h-12 items-center rounded-md px-4 font-semibold transition-colors',
              active
                ? 'border border-border bg-surface text-text shadow-card'
                : 'text-text-2 hover:bg-hover hover:text-text',
            )}
          >
            {page.title}
          </NavLink>
        );
      })}
    </nav>
  );
}

const skipLink =
  'sr-only z-200 rounded-md bg-accent px-4 py-3 font-semibold text-on-accent focus:not-sr-only focus:fixed focus:top-3 focus:left-3';

/**
 * Signature shell (#191). Care pages: a top bar with four tabs, search, text size, notifications,
 * the carer menu and a persistent Who's here button; on phones the tabs move to a bottom bar.
 * Who's here (/live) gets its own minimal screen: the page draws its own bar.
 */
export function AppShell() {
  const offsite = useAuth().status?.offsite_copy;
  const location = useLocation();
  const page = findPage(location.pathname);
  const pageTitle = page?.title ?? 'Page not found';
  const [searchOpen, setSearchOpen] = useState(false);
  const openSearch = useCallback(() => {
    setSearchOpen(true);
  }, []);
  useSearchShortcut(openSearch);
  const whoIsHere = page?.path === '/live';

  if (whoIsHere) {
    return (
      <div className="min-h-dvh bg-canvas text-text">
        <a href="#main" className={skipLink}>
          Skip to main content
        </a>
        <RouteAnnouncer title={pageTitle} />
        <main id="main" tabIndex={-1} className="min-h-dvh">
          <Outlet />
        </main>
      </div>
    );
  }

  return (
    <div className="min-h-dvh bg-canvas text-text">
      <a href="#main" className={skipLink}>
        Skip to main content
      </a>
      {/* Before the page: effects run in tree order, so a page that names itself more precisely
          (a person's profile) sets the title after this generic one, even on the same render. */}
      <RouteAnnouncer title={pageTitle} />
      <TopBar current={page?.tab ?? null} onOpenSearch={openSearch} />
      <main
        id="main"
        tabIndex={-1}
        className="mx-auto w-full max-w-[90rem] px-4 pt-6 pb-28 sm:px-5 md:pb-12 lg:px-7 lg:pt-8"
      >
        {page?.tab && <SectionTabs tab={page.tab} path={page.path} />}
        <Outlet />
      </main>
      <footer className="mx-auto hidden max-w-[90rem] px-7 pb-8 text-sm text-text-3 md:block">
        AARVI · Faces are processed by AARVI itself
        {offsite === false
          ? ' and never sent to another company.'
          : offsite
            ? '. An encrypted copy is kept with a storage provider, which cannot read it.'
            : '.'}
      </footer>
      <BottomTabs current={page?.tab ?? null} />
      <SearchDialog open={searchOpen} onOpenChange={setSearchOpen} />
    </div>
  );
}
