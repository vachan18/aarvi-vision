import * as Tooltip from '@radix-ui/react-tooltip';
import { ShieldCheck } from 'lucide-react';
import { NavLink, useLocation } from 'react-router';

import { findPage, NAV_GROUPS, NAV_ITEMS } from '@/app/router/navigation';
import { cn } from '@/lib/cn';

interface SidebarNavProps {
  /** Desktop rail: icons only, labels in tooltips and as accessible names. */
  collapsed?: boolean;
  /** Called with the chosen path when a link is activated. */
  onNavigate?: (path: string) => void;
}

export function SidebarNav({ collapsed = false, onNavigate }: SidebarNavProps) {
  // A child page (a person's profile) highlights its parent item (Manage people).
  const currentSection = findPage(useLocation().pathname)?.item.path;
  return (
    <>
      <nav aria-label="Main" className={cn('flex-1 overflow-y-auto py-4', collapsed ? 'px-3' : 'px-4')}>
        {NAV_GROUPS.map((group) => (
          <div key={group} className="mb-4">
            {collapsed ? (
              <hr className="mx-2 mb-3 border-border" />
            ) : (
              <p className="mb-1 px-3 font-mono text-xs tracking-wider text-text-3 uppercase">{group}</p>
            )}
            <ul className="flex flex-col gap-0.5">
              {NAV_ITEMS.filter((item) => item.group === group).map((item) => {
                const Icon = item.icon;
                const link = (
                  <NavLink
                    to={item.path}
                    end={item.path === '/'}
                    onClick={() => onNavigate?.(item.path)}
                    aria-label={collapsed ? item.label : undefined}
                    className={({ isActive }) =>
                      cn(
                        'relative flex h-11 items-center gap-3 rounded-md text-base font-medium transition-colors',
                        collapsed ? 'justify-center' : 'px-3',
                        isActive || currentSection === item.path
                          ? 'bg-active text-text before:absolute before:top-2 before:bottom-2 before:-left-4 before:w-[3px] before:rounded-r-full before:bg-accent'
                          : 'text-text-2 hover:bg-hover hover:text-text',
                      )
                    }
                  >
                    <Icon aria-hidden="true" className="size-5 shrink-0" />
                    {!collapsed && <span className="truncate">{item.label}</span>}
                  </NavLink>
                );
                return (
                  <li key={item.path}>
                    {collapsed ? (
                      <Tooltip.Root>
                        <Tooltip.Trigger asChild>{link}</Tooltip.Trigger>
                        <Tooltip.Portal>
                          <Tooltip.Content
                            side="right"
                            sideOffset={8}
                            className="z-60 rounded-md border border-border-2 bg-overlay px-2 py-1 text-sm text-text shadow-lg"
                          >
                            {item.label}
                          </Tooltip.Content>
                        </Tooltip.Portal>
                      </Tooltip.Root>
                    ) : (
                      link
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        ))}
      </nav>
      <div className={cn('border-t border-border', collapsed ? 'p-2' : 'p-4')}>
        <div
          className={cn(
            'flex items-start gap-3 rounded-lg border border-border bg-raised',
            collapsed ? 'justify-center p-2' : 'p-3',
          )}
          title={
            collapsed ? 'Private processing: faces stay on the device or server running AARVI' : undefined
          }
        >
          <ShieldCheck aria-hidden="true" className="mt-0.5 size-5 shrink-0 text-teal" />
          {collapsed ? (
            <span className="sr-only">
              Private processing: faces stay on the device or server running AARVI
            </span>
          ) : (
            <div>
              <p className="text-sm font-semibold text-text">Private processing</p>
              <p className="text-sm text-text-2">Faces stay on the device or server running AARVI.</p>
            </div>
          )}
        </div>
      </div>
    </>
  );
}
