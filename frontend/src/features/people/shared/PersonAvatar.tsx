import { UserIcon } from '@phosphor-icons/react';
import { useState } from 'react';

import { cn } from '@/lib/cn';
import { signatureColor, useSignature } from '@/lib/signatures';

interface PersonAvatarProps {
  src: string | null;
  /** With an id, the avatar wears the person's signature ring (Signature design, #190). */
  personId?: number;
  className?: string;
}

function SignatureRing({ personId, children }: { personId: number; children: React.ReactNode }) {
  const signature = useSignature(personId);
  return (
    <span
      data-signature={signature}
      className="flex shrink-0 rounded-full p-[3px]"
      style={{ background: signatureColor(signature) }}
    >
      {children}
    </span>
  );
}

/** The person's primary photo, or an icon when there is none or it fails to load. Decorative: the name is shown beside it. */
export function PersonAvatar({ src, personId, className }: PersonAvatarProps) {
  const [failed, setFailed] = useState(false);
  const photo = (
    <span
      className={cn(
        'flex shrink-0 items-center justify-center overflow-hidden rounded-full bg-sunken text-text-3',
        personId === undefined ? 'border border-border-2' : 'ring-2 ring-surface',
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
        <UserIcon aria-hidden="true" className="size-1/2" />
      )}
    </span>
  );
  return personId === undefined ? photo : <SignatureRing personId={personId}>{photo}</SignatureRing>;
}
