/** The AARVI mark (same artwork as the classic brand_mark macro). Decorative: the link around it is labelled. */
export function BrandMark({ className }: { className?: string }) {
  return (
    <svg className={className} viewBox="0 0 512 512" aria-hidden="true" focusable="false">
      <rect width="512" height="512" rx="128" fill="#0B1A2C" />
      <rect
        x="8"
        y="8"
        width="496"
        height="496"
        rx="120"
        fill="none"
        stroke="#48DDEB"
        strokeOpacity=".28"
        strokeWidth="16"
      />
      <path
        d="M96 256C152 168 360 168 416 256C360 344 152 344 96 256Z"
        fill="none"
        stroke="#48DDEB"
        strokeWidth="30"
        strokeLinejoin="round"
      />
      <circle cx="256" cy="256" r="58" fill="#45D6BC" />
      <circle cx="278" cy="234" r="16" fill="#0B1A2C" />
    </svg>
  );
}
