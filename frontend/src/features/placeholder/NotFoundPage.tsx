import { SearchX } from 'lucide-react';
import { Link } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { buttonVariants } from '@/components/ui/button';

export function NotFoundPage() {
  return (
    <>
      <PageHeader
        eyebrow="Error 404"
        title="Page not found"
        icon={SearchX}
        lead="This address does not match any AARVI page."
      />
      <Link to="/" className={buttonVariants({ variant: 'primary' })}>
        Go to the dashboard
      </Link>
    </>
  );
}
