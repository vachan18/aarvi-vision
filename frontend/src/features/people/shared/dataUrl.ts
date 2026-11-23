/**
 * Read an image as a data: URL for previews. The CSP allows `img-src 'self' data:`
 * but not blob:, so object URLs from URL.createObjectURL would not display.
 */
export function readAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') resolve(reader.result);
      else reject(new Error('The photo could not be read.'));
    };
    reader.onerror = () => {
      reject(reader.error ?? new Error('The photo could not be read.'));
    };
    reader.readAsDataURL(blob);
  });
}
