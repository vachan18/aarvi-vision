import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { useAuth } from '@/app/providers/AuthProvider';
import { useToast } from '@/app/providers/ToastProvider';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent } from '@/components/ui/dialog';
import { CheckboxField, TextField } from '@/components/ui/form-field';
import { ApiError } from '@/services/api/client';
import { peopleApi, peopleKeys } from '@/services/api/people';
import type { BatchSummary } from '@/services/api/schemas';

import { plural } from '../shared/format';
import { zipProblem } from '../shared/validation';

interface BatchUploadDialogProps {
  open: boolean;
  onClose: () => void;
}

const ACTION_LABEL: Partial<Record<string, string>> = {
  created: 'Added',
  updated: 'Photos added',
  failed: 'Failed',
};

/** Register many people from a ZIP with one folder per person (POST /api/people/batch). */
export function BatchUploadDialog({ open, onClose }: BatchUploadDialogProps) {
  // Until the server has answered, ask for the wider consent: it covers both cases.
  const offsite = useAuth().status?.offsite_copy ?? true;
  const queryClient = useQueryClient();
  const { notify } = useToast();
  const [file, setFile] = useState<File | null>(null);
  const [requireFace, setRequireFace] = useState(true);
  const [consent, setConsent] = useState(false);
  const [consentError, setConsentError] = useState<string | undefined>();
  const [error, setError] = useState<string | undefined>();
  const [result, setResult] = useState<BatchSummary | null>(null);
  const batch = useMutation({
    mutationFn: ({ zip, face }: { zip: File; face: boolean }) => peopleApi.batchRegister(zip, face),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: peopleKeys.all }),
  });

  const close = () => {
    if (batch.isPending) return;
    setFile(null);
    setError(undefined);
    setResult(null);
    setRequireFace(true);
    setConsent(false);
    setConsentError(undefined);
    onClose();
  };

  const submit = async () => {
    if (!file) {
      setError('Choose a ZIP archive.');
      return;
    }
    // Batch enrolment stores biometric data too, so it needs consent (#116).
    if (!consent) {
      setConsentError('Confirm that everyone in the archive has consented before registering them.');
      document.getElementById('batch-consent')?.focus();
      return;
    }
    try {
      const summary = await batch.mutateAsync({ zip: file, face: requireFace });
      setResult(summary);
      notify(
        `Batch finished: ${plural(summary.summary.persons_created, 'person', 'people')} added, ${plural(summary.summary.images_enrolled, 'photo')} enrolled.`,
        'success',
      );
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : 'The archive could not be processed. Try again.',
      );
    }
  };

  return (
    <Dialog
      open={open}
      onOpenChange={(next) => {
        if (!next) close();
      }}
    >
      <DialogContent
        title="Batch registration"
        description="Upload a ZIP with one folder per person, named after them, containing their photos."
        className="max-h-[calc(100dvh-2rem)] w-[min(40rem,calc(100vw-2rem))] overflow-y-auto"
      >
        {result ? (
          <BatchResult result={result} onDone={close} />
        ) : (
          <form
            noValidate
            className="flex flex-col gap-4"
            onSubmit={(event) => {
              event.preventDefault();
              void submit();
            }}
          >
            <TextField
              id="batch-zip-input"
              label="ZIP archive"
              type="file"
              accept=".zip,application/zip"
              hint="For example Asha/front.jpg and Ravi/front.jpg. Up to 50 MB."
              error={error}
              onChange={(event) => {
                const chosen = event.target.files?.[0] ?? null;
                const problem = chosen ? zipProblem(chosen) : null;
                setError(problem ?? undefined);
                setFile(problem ? null : chosen);
              }}
            />
            <CheckboxField
              id="batch-consent"
              required
              label="Everyone in this archive has consented"
              hint={`Each person gave explicit permission to store and process their facial image${
                offsite
                  ? ', and to keep an encrypted copy of their name, photos, face data and history with a storage provider that cannot read it.'
                  : ' on this device.'
              }`}
              error={consentError}
              checked={consent}
              onChange={(event) => {
                setConsent(event.target.checked);
                if (event.target.checked) setConsentError(undefined);
              }}
            />
            <CheckboxField
              id="batch-require-face"
              label="Only accept photos with a detectable face"
              hint="Recommended. Photos without a clear face are skipped."
              checked={requireFace}
              onChange={(event) => {
                setRequireFace(event.target.checked);
              }}
            />
            {batch.isPending && (
              <p role="status" className="text-sm text-text-2">
                Processing the archive. This can take a minute for many photos…
              </p>
            )}
            <div className="flex justify-end gap-2">
              <Button variant="ghost" disabled={batch.isPending} onClick={close}>
                Cancel
              </Button>
              <Button type="submit" variant="primary" disabled={batch.isPending}>
                {batch.isPending ? 'Processing…' : 'Process batch'}
              </Button>
            </div>
          </form>
        )}
      </DialogContent>
    </Dialog>
  );
}

function BatchResult({ result, onDone }: { result: BatchSummary; onDone: () => void }) {
  return (
    <div className="flex flex-col gap-4">
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <Stat label="People added" value={result.summary.persons_created} />
        <Stat label="People updated" value={result.summary.persons_updated} />
        <Stat label="Photos enrolled" value={result.summary.images_enrolled} />
        <Stat label="Files skipped" value={result.summary.skipped_files} />
      </dl>
      {result.results.length > 0 && (
        <table className="w-full text-left text-sm">
          <caption className="sr-only">Result for each person</caption>
          <thead className="text-text-2">
            <tr>
              <th scope="col" className="py-1 pr-3 font-medium">
                Person
              </th>
              <th scope="col" className="py-1 pr-3 font-medium">
                Result
              </th>
              <th scope="col" className="py-1 font-medium">
                Photos
              </th>
            </tr>
          </thead>
          <tbody>
            {result.results.map((row) => (
              <tr key={`${row.person}-${row.action}`} className="border-t border-border">
                <td className="py-1.5 pr-3 text-text">{row.person}</td>
                <td className="py-1.5 pr-3 text-text">
                  {ACTION_LABEL[row.action] ?? row.action}
                  {row.errors.length > 0 && <span className="block text-danger">{row.errors.join(' ')}</span>}
                </td>
                <td className="py-1.5 text-text">{row.images_enrolled}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {result.skipped.length > 0 && (
        <div>
          <h3 className="font-semibold text-text">Skipped files</h3>
          <ul className="mt-1 list-disc pl-5 text-sm text-text-2">
            {result.skipped.map((item) => (
              <li key={`${item.filename}-${item.reason}`}>
                <span className="text-text">{item.filename}</span>: {item.reason}
              </li>
            ))}
          </ul>
        </div>
      )}
      <div className="flex justify-end">
        <Button variant="primary" onClick={onDone}>
          Done
        </Button>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-md bg-sunken px-3 py-2">
      <dt className="text-xs text-text-2">{label}</dt>
      <dd className="text-xl font-semibold text-text">{value}</dd>
    </div>
  );
}
