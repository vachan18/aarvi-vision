import { z } from 'zod';

/** Same rules as app/validators.py validate_person_name: trimmed, required, at most 100 characters. */
export const personNameSchema = z
  .string()
  .trim()
  .min(1, 'Enter the person’s name to continue.')
  .max(100, 'Use 100 characters or fewer for the name.');

/** Limit for the chosen file: preparePhoto shrinks it before upload. Types: ALLOWED_IMAGE_EXTENSIONS. */
export const MAX_PHOTO_BYTES = 25 * 1024 * 1024;
const PHOTO_TYPES = ['image/jpeg', 'image/png', 'image/webp'];
const PHOTO_EXTENSION = /\.(jpe?g|png|webp)$/i;

/** Check a chosen photo before upload. Returns a message, or null when it is acceptable. */
export function photoProblem(file: File): string | null {
  if (!PHOTO_TYPES.includes(file.type) && !PHOTO_EXTENSION.test(file.name)) {
    return `“${file.name}” is not a supported format. Use a JPEG, PNG or WEBP photo.`;
  }
  if (file.size === 0) return `“${file.name}” is empty.`;
  if (file.size > MAX_PHOTO_BYTES) return `“${file.name}” is larger than 25 MB. Choose a smaller photo.`;
  return null;
}

export const ZIP_MAX_BYTES = 50 * 1024 * 1024;

/** Backup and batch uploads: a .zip of at most 50 MB (the server's limit). */
export function zipProblem(file: File): string | null {
  if (!/\.zip$/i.test(file.name)) return `“${file.name}” is not a ZIP archive.`;
  if (file.size > ZIP_MAX_BYTES) return `“${file.name}” is larger than 50 MB.`;
  return null;
}
