import { Link } from 'react-router';

import { PageHeader } from '@/components/layout/PageHeader';
import { buttonVariants } from '@/components/ui/button';

export function NotFoundPage() {
  return (
    <>
      <PageHeader title="Page not found" lead="This address does not match any AARVI page." />
      <Link to="/" className={buttonVariants({ variant: 'primary' })}>
        Go to Home
      </Link>
    </>
  );
}
