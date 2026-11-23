import { z } from 'zod';

import { personNameSchema } from '../shared/validation';

export const RETENTION_MIN_DAYS = 1;
export const RETENTION_MAX_DAYS = 365;

/** Step 1 of the wizard: who the person is, consent, and whether the profile is temporary. */
export const detailsSchema = z
  .object({
    name: personNameSchema,
    consent: z.boolean().refine((given) => given, 'Confirm you have this person’s consent to continue.'),
    isGuest: z.boolean(),
    /** Kept as typed text; checked only for temporary visitors. */
    expiresInDays: z.string(),
  })
  .superRefine((values, ctx) => {
    if (!values.isGuest) return;
    const text = values.expiresInDays.trim();
    const days = Number(text);
    if (!/^\d+$/.test(text) || days < RETENTION_MIN_DAYS || days > RETENTION_MAX_DAYS) {
      ctx.addIssue({
        code: 'custom',
        path: ['expiresInDays'],
        message: `Enter a whole number of days from ${RETENTION_MIN_DAYS} to ${RETENTION_MAX_DAYS}.`,
      });
    }
  });

export type DetailsForm = z.infer<typeof detailsSchema>;

export const DETAILS_DEFAULTS: DetailsForm = {
  name: '',
  consent: false,
  isGuest: false,
  expiresInDays: '30',
};

/** Field ids in the order they appear, for the error summary. */
export const DETAIL_FIELDS = ['name', 'consent', 'expiresInDays'] as const;
export const detailFieldId = (field: (typeof DETAIL_FIELDS)[number]) => `register-${field}`;
