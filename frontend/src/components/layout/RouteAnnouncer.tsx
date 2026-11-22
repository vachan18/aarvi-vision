import { useEffect, useRef, useState } from 'react';
import { useLocation } from 'react-router';

/**
 * Client-side navigation does not reload the page, so screen readers would say
 * nothing. On each route change this sets the document title, announces the new
 * page and moves focus to its main heading (or <main>), like a page load would.
 */
export function RouteAnnouncer({ title }: { title: string }) {
  const location = useLocation();
  const [message, setMessage] = useState('');
  const firstRender = useRef(true);

  useEffect(() => {
    document.title = `${title} | AARVI`;
    if (firstRender.current) {
      firstRender.current = false;
      return;
    }
    setMessage(`${title} page`);
    const heading = document.querySelector<HTMLElement>('main h1');
    const target = heading ?? document.getElementById('main');
    if (target) {
      if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
      target.focus({ preventScroll: false });
    }
  }, [location.pathname, title]);

  return (
    <div className="sr-only" role="status" aria-live="polite" aria-atomic="true">
      {message}
    </div>
  );
}
