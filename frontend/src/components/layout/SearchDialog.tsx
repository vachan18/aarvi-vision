import * as DialogPrimitive from '@radix-ui/react-dialog';
import { MagnifyingGlassIcon, UserIcon } from '@phosphor-icons/react';
import { useQuery } from '@tanstack/react-query';
import { useId, useMemo, useRef, useState, type KeyboardEvent } from 'react';
import { useNavigate } from 'react-router';

import { PAGES } from '@/app/router/navigation';
import { useDebouncedValue } from '@/hooks/useDebouncedValue';
import { cn } from '@/lib/cn';
import { peopleApi, peopleKeys } from '@/services/api/people';

interface Result {
  id: string;
  label: string;
  detail: string;
  to: string;
  kind: 'page' | 'person';
}

function matches(text: string, query: string): boolean {
  return text.toLowerCase().includes(query.toLowerCase());
}

/**
 * Search (Ctrl K): pages and settings by name or keyword, and people by name (GET /api/persons?q=).
 * A combobox with a listbox of results: arrow keys move, Enter opens, Escape closes.
 */
export function SearchDialog({
  open,
  onOpenChange,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [active, setActive] = useState(0);
  const listId = useId();
  const input = useRef<HTMLInputElement>(null);
  const debounced = useDebouncedValue(query.trim(), 200);

  const people = useQuery({
    queryKey: peopleKeys.list(debounced),
    queryFn: ({ signal }) => peopleApi.list(debounced, signal),
    enabled: open && debounced.length > 0,
  });

  const results = useMemo<Result[]>(() => {
    const q = query.trim();
    const pages = PAGES.filter(
      (page) => !q || matches(`${page.title} ${page.summary} ${page.keywords ?? ''}`, q),
    ).map<Result>((page) => ({
      id: `page-${page.path}`,
      label: page.title,
      detail: page.summary,
      to: page.path,
      kind: 'page',
    }));
    const persons =
      q && debounced === q
        ? (people.data?.persons ?? []).slice(0, 6).map<Result>((person) => ({
            id: `person-${person.id}`,
            label: person.name,
            detail: person.is_guest ? 'Visitor' : 'Person',
            to: `/person/${person.id}`,
            kind: 'person',
          }))
        : [];
    return [...persons, ...pages];
  }, [query, debounced, people.data]);

  const go = (result: Result | undefined) => {
    if (!result) return;
    onOpenChange(false);
    setQuery('');
    void navigate(result.to);
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((index) => Math.min(results.length - 1, index + 1));
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((index) => Math.max(0, index - 1));
    } else if (event.key === 'Enter') {
      event.preventDefault();
      go(results[active]);
    }
  };

  const activeId = results[active] ? `${listId}-${results[active].id}` : undefined;

  return (
    <DialogPrimitive.Root open={open} onOpenChange={onOpenChange}>
      <DialogPrimitive.Portal>
        <DialogPrimitive.Overlay className="fixed inset-0 z-100 bg-scrim" />
        <DialogPrimitive.Content
          aria-describedby={undefined}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            input.current?.focus();
          }}
          className="fixed top-[12vh] left-1/2 z-100 w-[min(40rem,calc(100vw-1.5rem))] -translate-x-1/2 overflow-hidden rounded-xl border border-border bg-surface shadow-float"
        >
          <DialogPrimitive.Title className="sr-only">Search</DialogPrimitive.Title>
          <div className="flex items-center gap-3 border-b border-border px-4">
            <MagnifyingGlassIcon className="size-6 shrink-0 text-text-3" />
            <input
              ref={input}
              value={query}
              onChange={(event) => {
                setQuery(event.target.value);
                setActive(0);
              }}
              onKeyDown={onKeyDown}
              role="combobox"
              aria-expanded={results.length > 0}
              aria-controls={listId}
              aria-activedescendant={activeId}
              aria-autocomplete="list"
              aria-label="Search people, pages and settings"
              placeholder="Search people, pages and settings"
              className="h-16 min-w-0 flex-1 bg-transparent text-lg text-text outline-none placeholder:text-text-3"
            />
            <kbd className="rounded-xs border border-border-2 px-1.5 text-xs font-semibold text-text-2">
              Esc
            </kbd>
          </div>
          {results.length === 0 && (
            <p role="status" className="px-3 py-6 text-center text-text-2">
              {people.isFetching ? 'Searching…' : `Nothing matches “${query.trim()}”.`}
            </p>
          )}
          <div
            id={listId}
            role="listbox"
            aria-label="Results"
            className="max-h-[60vh] overflow-y-auto p-2 empty:hidden"
          >
            {results.map((result, index) => {
              const page = result.kind === 'page' ? PAGES.find((p) => p.path === result.to) : undefined;
              const Icon = page?.icon ?? UserIcon;
              return (
                // Keys are handled by the combobox input (aria-activedescendant); a click is the pointer path.
                // eslint-disable-next-line jsx-a11y/click-events-have-key-events
                <div
                  key={result.id}
                  id={`${listId}-${result.id}`}
                  role="option"
                  tabIndex={-1}
                  aria-selected={index === active}
                  onClick={() => {
                    go(result);
                  }}
                  onMouseMove={() => {
                    setActive(index);
                  }}
                  className={cn(
                    'flex min-h-14 cursor-pointer items-center gap-3 rounded-md px-3 py-2',
                    index === active ? 'bg-accent-soft' : '',
                  )}
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-sm bg-subtle text-accent-text">
                    <Icon className="size-5" />
                  </span>
                  <span className="min-w-0">
                    <span className="block font-semibold text-text">{result.label}</span>
                    <span className="block truncate text-sm text-text-2">{result.detail}</span>
                  </span>
                </div>
              );
            })}
          </div>
        </DialogPrimitive.Content>
      </DialogPrimitive.Portal>
    </DialogPrimitive.Root>
  );
}
