/** Frame capture helpers. Frames exist only in memory and in the request to the local server. */

export interface Frame {
  dataUrl: string;
  width: number;
  height: number;
  /** Uploads only: the scaled picture, drawn under the overlay because there is no live video. */
  image?: CanvasImageSource;
}

const JPEG_QUALITY = 0.85; // same as the classic page

/** Grab the current video frame as a JPEG data URL, or null if the video has no frame yet. */
export function captureVideoFrame(
  video: HTMLVideoElement,
  canvas: HTMLCanvasElement,
  maxSide = Number.POSITIVE_INFINITY,
  quality = JPEG_QUALITY,
): Frame | null {
  const sourceWidth = video.videoWidth;
  const sourceHeight = video.videoHeight;
  if (!sourceWidth || !sourceHeight) return null;
  const scale = Math.min(1, maxSide / Math.max(sourceWidth, sourceHeight));
  const width = Math.max(1, Math.round(sourceWidth * scale));
  const height = Math.max(1, Math.round(sourceHeight * scale));
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return null;
  ctx.drawImage(video, 0, 0, width, height);
  return { dataUrl: canvas.toDataURL('image/jpeg', quality), width, height };
}

/** Read an image file, scaling it so the longer side is at most 1280 px (avoids 413 errors). */
export function loadImageFile(file: File, maxSide = 1280): Promise<Frame> {
  return new Promise((resolve, reject) => {
    if (!file.type.startsWith('image/')) {
      reject(new Error('Choose an image file (JPEG, PNG or WebP).'));
      return;
    }
    // A data: URL, not a blob: URL: the CSP's img-src allows 'self' and data: only.
    const reader = new FileReader();
    const image = new Image();
    reader.onload = () => {
      if (typeof reader.result === 'string') image.src = reader.result;
      else reject(new Error('The image could not be read. Try a different file.'));
    };
    reader.onerror = () => {
      reject(new Error('The image could not be read. Try a different file.'));
    };
    image.onload = () => {
      const scale = Math.min(1, maxSide / Math.max(image.naturalWidth, image.naturalHeight));
      const width = Math.round(image.naturalWidth * scale);
      const height = Math.round(image.naturalHeight * scale);
      const canvas = document.createElement('canvas');
      canvas.width = width;
      canvas.height = height;
      const ctx = canvas.getContext('2d');
      if (!ctx) {
        reject(new Error('This browser cannot read the image.'));
        return;
      }
      ctx.drawImage(image, 0, 0, width, height);
      resolve({ dataUrl: canvas.toDataURL('image/jpeg', JPEG_QUALITY), width, height, image: canvas });
    };
    image.onerror = () => {
      reject(new Error('The image could not be read. Try a different file.'));
    };
    reader.readAsDataURL(file);
  });
}
