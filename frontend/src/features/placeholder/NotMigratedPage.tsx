import { ArrowSquareOutIcon } from '@phosphor-icons/react';

import type { NavItem } from '@/app/router/navigation';
import { PageHeader } from '@/components/layout/PageHeader';
import { buttonVariants } from '@/components/ui/button';
import { Panel } from '@/components/ui/panel';

/**
 * A page that has not moved to the new interface yet. It sends people to the
 * working classic page instead of showing an empty or fake version.
 */
export function NotMigratedPage({ item }: { item: NavItem }) {
  return (
    <>
      <PageHeader eyebrow="Not moved yet" title={item.title} icon={item.icon} lead={item.summary} />
      <Panel title="Use the current version for now">
        <p className="mb-4 max-w-prose text-text-2">
          This page has not moved to the new interface yet (planned in {item.phase}). The current version has
          every feature and keeps your settings.
        </p>
        {/* A full page load: the classic page is served by Flask, not by this app. */}
        <a href={item.classicHref} className={buttonVariants({ variant: 'primary' })}>
          Open {item.label}
          <ArrowSquareOutIcon aria-hidden="true" />
        </a>
      </Panel>
    </>
  );
}
