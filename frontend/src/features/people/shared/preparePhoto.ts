/** Long side of an uploaded photo: far more than face recognition needs. */
const MAX_SIDE = 1600;
const JPEG_QUALITY = 0.9;
/** Smaller files go as they are: four of them fit easily in the server's 10 MB request limit. */
const SHRINK_ABOVE_BYTES = 1024 * 1024;

const unreadable = () => new Error('The photo could not be read.');

/**
 * Shrink a large photo before upload. Several phone photos together pass the server's request
 * limit, and a small server needs long to analyse them. Rejects if the photo cannot be decoded.
 */
export async function preparePhoto(photo: Blob, filename: string): Promise<{ blob: Blob; filename: string }> {
  if (photo.size <= SHRINK_ABOVE_BYTES) return { blob: photo, filename };
  const bitmap = await createImageBitmap(photo, { imageOrientation: 'from-image' });
  try {
    const scale = Math.min(1, MAX_SIDE / Math.max(bitmap.width, bitmap.height));
    const canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.round(bitmap.width * scale));
    canvas.height = Math.max(1, Math.round(bitmap.height * scale));
    const context = canvas.getContext('2d');
    if (!context) throw unreadable();
    context.drawImage(bitmap, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((resolve) => {
      canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY);
    });
    if (!blob) throw unreadable();
    return { blob, filename: filename.replace(/\.[^.]*$/, '') + '.jpg' };
  } finally {
    bitmap.close();
  }
}
