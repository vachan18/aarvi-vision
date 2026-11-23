import { UserRound } from 'lucide-react';
import { useState } from 'react';

import { cn } from '@/lib/cn';

interface PersonAvatarProps {
  src: string | null;
  className?: string;
}

/** The person's primary photo, or an icon when there is none or it fails to load. Decorative: the name is shown beside it. */
export function PersonAvatar({ src, className }: PersonAvatarProps) {
  const [failed, setFailed] = useState(false);
  return (
    <span
      className={cn(
        'flex shrink-0 items-center justify-center overflow-hidden rounded-full border border-border-2 bg-sunken text-text-3',
        className,
      )}
    >
      {src && !failed ? (
        <img
          src={src}
          alt=""
          loading="lazy"
          decoding="async"
          className="size-full object-cover"
          onError={() => {
            setFailed(true);
          }}
        />
      ) : (
        <UserRound aria-hidden="true" className="size-1/2" />
      )}
    </span>
  );
}
