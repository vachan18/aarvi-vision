import type { ReactNode } from 'react';

interface PageHeaderProps {
  title: string;
  /** One line under the heading: counts, the date or what the page is for. */
  lead?: ReactNode;
  actions?: ReactNode;
}

/** The page's single <h1> with a supporting line and its main actions (Signature layout, #191). */
export function PageHeader({ title, lead, actions }: PageHeaderProps) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        <h1 tabIndex={-1} className="text-3xl leading-tight font-semibold text-text md:text-[2rem]">
          {title}
        </h1>
        {lead && <p className="mt-1 text-md text-text-2">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2.5">{actions}</div>}
    </header>
  );
}
