import { afterEach, expect, it, vi } from 'vitest';

import { preparePhoto } from './preparePhoto';

const MB = 1024 * 1024;
const photo = (bytes: number) => new File([new Uint8Array(bytes)], 'IMG_1.HEIF.png', { type: 'image/png' });

function stubCanvas(width: number, height: number) {
  const close = vi.fn();
  const decode = vi.fn(() => Promise.resolve({ width, height, close }));
  vi.stubGlobal('createImageBitmap', decode);
  const drawImage = vi.fn();
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({ drawImage } as never);
  vi.spyOn(HTMLCanvasElement.prototype, 'toBlob').mockImplementation((done, type) => {
    done(new Blob(['small'], { type: type ?? '' }));
  });
  return { close, decode, drawImage };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it('shrinks a large phone photo to a JPEG of at most 1600 px, the right way up', async () => {
  const { close, decode, drawImage } = stubCanvas(3000, 4000);
  const original = photo(3 * MB);
  const result = await preparePhoto(original, original.name);

  expect(decode).toHaveBeenCalledWith(original, { imageOrientation: 'from-image' });
  expect(drawImage).toHaveBeenCalledWith(expect.anything(), 0, 0, 1200, 1600);
  expect(result.blob.type).toBe('image/jpeg');
  expect(result.filename).toBe('IMG_1.HEIF.jpg');
  expect(close).toHaveBeenCalled();
});

it('sends a small photo unchanged', async () => {
  const { decode } = stubCanvas(640, 480);
  const original = photo(MB);

  expect(await preparePhoto(original, original.name)).toEqual({ blob: original, filename: original.name });
  expect(decode).not.toHaveBeenCalled();
});

it('rejects a large file that is not a readable picture', async () => {
  vi.stubGlobal('createImageBitmap', () => Promise.reject(new DOMException('bad', 'InvalidStateError')));
  await expect(preparePhoto(photo(2 * MB), 'x.png')).rejects.toThrow();
});
