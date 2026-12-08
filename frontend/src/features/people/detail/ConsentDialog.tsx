import { useQuery } from '@tanstack/react-query';
import { DownloadSimpleIcon, SealCheckIcon, WarningIcon } from '@phosphor-icons/react';

import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { ApiError, saveDownload } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { ConsentCertificate } from '@/services/api/schemas';

import { formatDate } from '../shared/format';

interface ConsentDialogProps {
  personId: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

function downloadCertificate(certificate: ConsentCertificate) {
  const blob = new Blob([JSON.stringify(certificate, null, 2)], { type: 'application/json' });
  saveDownload({ blob, filename: `${certificate.certificate_id}.json` });
}

/** The biometric consent certificate recorded at registration (GET /api/persons/:id/consent). */
export function ConsentDialog({ personId, open, onOpenChange }: ConsentDialogProps) {
  const consent = useQuery({
    queryKey: peopleKeys.consent(personId),
    queryFn: ({ signal }) => peopleApi.consent(personId, signal),
    enabled: open,
  });
  const certificate = consent.data?.consent;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title="Consent certificate"
        description="The record of biometric consent stored when this person was registered."
        className="max-h-[calc(100dvh-2rem)] w-[min(40rem,calc(100vw-2rem))] overflow-y-auto"
      >
        {consent.isPending ? (
          <p role="status" className="text-text-2">
            Loading the certificate…
          </p>
        ) : consent.isError ? (
          <div role="alert" className="flex flex-col items-start gap-3">
            <p className="flex items-center gap-2 text-danger">
              <WarningIcon aria-hidden="true" className="size-4" />
              {consent.error instanceof ApiError
                ? consent.error.message
                : 'The certificate could not be loaded.'}
            </p>
            <Button onClick={() => void consent.refetch()}>Try again</Button>
          </div>
        ) : certificate ? (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone="success">{certificate.consent_status}</Badge>
              {certificate.verified ? (
                <Badge tone="success">
                  <SealCheckIcon aria-hidden="true" />
                  Policy hash verified
                </Badge>
              ) : (
                <Badge tone="warning">Policy hash not verified</Badge>
              )}
            </div>
            <dl className="grid grid-cols-1 gap-x-4 gap-y-2 text-sm sm:grid-cols-[max-content_1fr]">
              <dt className="text-text-2">Certificate</dt>
              <dd className="font-mono break-all text-text">{certificate.certificate_id}</dd>
              <dt className="text-text-2">Person</dt>
              <dd className="text-text">
                {certificate.person_name} (ID #{certificate.person_id})
              </dd>
              <dt className="text-text-2">Given</dt>
              <dd className="text-text">{formatDate(certificate.consent_timestamp_utc, true)}</dd>
              <dt className="text-text-2">Policy version</dt>
              <dd className="text-text">{certificate.consent_version ?? 'v1.0'}</dd>
              <dt className="text-text-2">Policy SHA-256</dt>
              <dd className="font-mono text-xs break-all text-text">
                {certificate.policy_sha256_hash ?? 'Not recorded'}
              </dd>
              <dt className="text-text-2">Storage</dt>
              <dd className="text-text">{certificate.storage_guarantee}</dd>
            </dl>
            <blockquote className="rounded-md border-l-4 border-accent bg-sunken px-4 py-3 text-sm text-text-2">
              {certificate.policy_text}
            </blockquote>
            <div className="flex justify-end">
              <Button
                onClick={() => {
                  downloadCertificate(certificate);
                }}
              >
                <DownloadSimpleIcon aria-hidden="true" />
                Download JSON
              </Button>
            </div>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
