import { useId } from 'react';

/**
 * The AARVI mark: an A folded like a ribbon, with soundwave bars for spoken output.
 * Source artwork: app/static/img/aarvi-mark.svg. The bars are one colour per theme so they
 * stay visible on dark surfaces. Decorative: the link around it is labelled.
 */
export function BrandMark({ className }: { className?: string }) {
  // Gradient ids must be unique per instance: the mark can appear more than once on a page.
  const id = useId();
  const front = `${id}-front`;
  const back = `${id}-back`;
  return (
    <svg className={className} viewBox="32 36 448 448" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={front} x1="78" y1="367" x2="296" y2="66" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#38AEFF" />
          <stop offset="0.55" stopColor="#7B7BF7" />
          <stop offset="1" stopColor="#A55CF2" />
        </linearGradient>
        <linearGradient id={back} x1="313.1" y1="182.9" x2="434" y2="367" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#2E1A8C" />
          <stop offset="0.3" stopColor="#5B34E0" />
          <stop offset="1" stopColor="#9A48F5" />
        </linearGradient>
      </defs>
      <g fill="none" strokeWidth="78" strokeLinecap="round">
        <path d="M313.1 182.9L434 367" stroke={`url(#${back})`} />
        <path
          d="M78 367L198.9 182.9A68.3 68.3 0 0 1 313.1 182.9L320.8 194.6"
          strokeLinejoin="round"
          stroke={`url(#${front})`}
        />
      </g>
      <g className="fill-[#6D4AEF] dark:fill-[#C4B5FD]">
        <rect x="176" y="335" width="18" height="35" rx="9" />
        <rect x="211" y="311" width="18" height="81" rx="9" />
        <rect x="247" y="281" width="18" height="140" rx="9" />
        <rect x="283" y="311" width="18" height="81" rx="9" />
        <rect x="318" y="335" width="18" height="35" rx="9" />
      </g>
    </svg>
  );
}
