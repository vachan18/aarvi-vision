import type { Face } from '@/services/api/recognition';

/**
 * Draws face boxes and labels over the camera view. Colours come from the AARVI
 * tokens (success / warning / danger), with --c-text-inverse for label text, so
 * the overlay follows the theme and keeps readable contrast. Boxes are smoothed
 * between frames unless the user prefers reduced motion.
 */

export type BoxMemory = Map<string, Face['box']>;

const SMOOTHING = 0.55;

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

export function overlayPalette() {
  return {
    recognized: token('--c-success', '#45D6BC'),
    uncertain: token('--c-warning', '#F5B94A'),
    confirming: token('--c-warning', '#F5B94A'),
    unknown: token('--c-danger', '#FF7A7A'),
    labelText: token('--c-text-inverse', '#04121B'),
  };
}

export function faceLabel(face: Face): string {
  const pct = face.similarity > 0 ? ` ${Math.round(face.similarity * 100)}%` : '';
  if (face.status === 'recognized') return `${face.name ?? 'Recognized'}${pct}`;
  if (face.status === 'uncertain') return `Not sure${pct}`;
  if (face.status === 'confirming') return 'Checking…';
  return 'Not recognized';
}

export function drawDetections(
  canvas: HTMLCanvasElement,
  faces: Face[],
  width: number,
  height: number,
  memory: BoxMemory,
  reducedMotion: boolean,
  background?: CanvasImageSource,
): void {
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return;
  ctx.clearRect(0, 0, width, height);
  if (background) ctx.drawImage(background, 0, 0, width, height);
  const palette = overlayPalette();
  const seen = new Set<string>();

  faces.forEach((face, index) => {
    const key = face.track_id
      ? `track_${face.track_id}`
      : face.person_id !== null
        ? `person_${face.person_id}`
        : `face_${index}`;
    seen.add(key);
    const previous = memory.get(key);
    const box =
      previous && !reducedMotion
        ? {
            x: previous.x + (face.box.x - previous.x) * SMOOTHING,
            y: previous.y + (face.box.y - previous.y) * SMOOTHING,
            width: previous.width + (face.box.width - previous.width) * SMOOTHING,
            height: previous.height + (face.box.height - previous.height) * SMOOTHING,
          }
        : face.box;
    memory.set(key, box);

    const color = palette[face.status];
    const line = Math.max(3, Math.round(width / 260));

    // Box with emphasised corners.
    ctx.lineWidth = Math.max(1, line - 2);
    ctx.strokeStyle = color;
    ctx.globalAlpha = 0.6;
    ctx.strokeRect(box.x, box.y, box.width, box.height);
    ctx.globalAlpha = 1;
    ctx.lineWidth = line;
    ctx.lineCap = 'round';
    const c = Math.max(12, Math.min(box.width, box.height) * 0.22);
    const corners: [number, number, number, number, number, number][] = [
      [box.x, box.y + c, box.x, box.y, box.x + c, box.y],
      [box.x + box.width - c, box.y, box.x + box.width, box.y, box.x + box.width, box.y + c],
      [box.x, box.y + box.height - c, box.x, box.y + box.height, box.x + c, box.y + box.height],
      [
        box.x + box.width - c,
        box.y + box.height,
        box.x + box.width,
        box.y + box.height,
        box.x + box.width,
        box.y + box.height - c,
      ],
    ];
    for (const [x1, y1, x2, y2, x3, y3] of corners) {
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.lineTo(x3, y3);
      ctx.stroke();
    }

    // Label pill above the box (inside the frame at the top edge).
    const label = faceLabel(face);
    const fontSize = Math.max(14, Math.round(width / 40));
    ctx.font = `600 ${fontSize}px "Geist Variable", system-ui, sans-serif`;
    const pad = Math.round(fontSize * 0.45);
    const textWidth = ctx.measureText(label).width;
    const pillHeight = fontSize + pad * 1.4;
    const pillY = box.y - pillHeight - 6 >= 0 ? box.y - pillHeight - 6 : box.y + 6;
    ctx.fillStyle = color;
    ctx.beginPath();
    ctx.roundRect(box.x, pillY, textWidth + pad * 2, pillHeight, 6);
    ctx.fill();
    ctx.fillStyle = palette.labelText;
    ctx.textBaseline = 'middle';
    ctx.fillText(label, box.x + pad, pillY + pillHeight / 2);
  });

  // Forget faces that left the view, so a returning face is not smoothed from an old spot.
  for (const key of memory.keys()) if (!seen.has(key)) memory.delete(key);
}

export function clearOverlay(canvas: HTMLCanvasElement | null): void {
  canvas?.getContext('2d')?.clearRect(0, 0, canvas.width, canvas.height);
}

/** Save the current frame with its annotations and a timestamp as a PNG download. */
export function saveSnapshot(video: HTMLVideoElement, overlay: HTMLCanvasElement | null): boolean {
  const width = video.videoWidth;
  const height = video.videoHeight;
  if (!width || !height) return false;
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d');
  if (!ctx) return false;
  ctx.drawImage(video, 0, 0, width, height);
  if (overlay?.width) ctx.drawImage(overlay, 0, 0, width, height);
  const stamp = new Date().toISOString().replace('T', ' ').slice(0, 19);
  ctx.fillStyle = 'rgba(0, 0, 0, 0.65)';
  ctx.fillRect(10, height - 36, 320, 26);
  ctx.fillStyle = '#ffffff';
  ctx.font = '600 13px system-ui, sans-serif';
  ctx.textBaseline = 'middle';
  ctx.fillText(`AARVI • ${stamp} UTC`, 18, height - 23);
  const link = document.createElement('a');
  link.href = canvas.toDataURL('image/png');
  link.download = `aarvi-snapshot-${Date.now()}.png`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  return true;
}
