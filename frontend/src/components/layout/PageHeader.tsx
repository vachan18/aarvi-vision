import type { LucideIcon } from 'lucide-react';
import type { ReactNode } from 'react';

interface PageHeaderProps {
  eyebrow: string;
  title: string;
  lead?: ReactNode;
  icon?: LucideIcon;
  actions?: ReactNode;
}

/** Eyebrow, the page's single <h1> and a lead paragraph, as on the classic pages. */
export function PageHeader({ eyebrow, title, lead, icon: Icon, actions }: PageHeaderProps) {
  return (
    <header className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div className="max-w-3xl">
        <p className="mb-2 flex items-center gap-2 font-mono text-xs tracking-widest text-accent-text uppercase">
          {Icon && <Icon aria-hidden="true" className="size-4" />}
          {eyebrow}
        </p>
        <h1 tabIndex={-1} className="text-3xl font-bold text-text md:text-4xl">
          {title}
        </h1>
        {lead && <p className="mt-3 text-md text-text-2">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}
