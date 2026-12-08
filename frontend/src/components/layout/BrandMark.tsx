/**
 * The AARVI mark in the Signature colours: an aubergine tile with a marigold eye (#190).
 * The classic pages keep the navy and cyan artwork until O5 (#144).
 * Decorative: the link around it is labelled.
 */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 64 64" aria-hidden="true" focusable="false">
      <rect width="64" height="64" rx="16" fill="#1E1A2E" />
      <path
        d="M10 32C18 19 46 19 54 32C46 45 18 45 10 32Z"
        fill="none"
        stroke="#FFC233"
        strokeWidth="4.5"
        strokeLinejoin="round"
      />
      <circle cx="32" cy="32" r="8" fill="#FFC233" />
      <circle cx="35" cy="29" r="2.4" fill="#1E1A2E" />
    </svg>
  );
}
