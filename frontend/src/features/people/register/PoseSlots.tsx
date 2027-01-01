import { CameraIcon, ImagesSquareIcon, TrashIcon, UploadSimpleIcon } from '@phosphor-icons/react';
import { useEffect, useRef, useState } from 'react';

import { Badge } from '@/components/ui/badge';
import { Button, IconButton } from '@/components/ui/button';
import { cn } from '@/lib/cn';

import { photoProblem } from '../shared/validation';
import { POSE_SLOTS, slotInputId } from './poses';
import { filledCount, type Slots } from './usePhotoSlots';

interface PoseSlotsProps {
  slots: Slots;
  onPhoto: (index: number, file: File) => void;
  onRemove: (index: number) => void;
  /** Radix returns focus to the button that opened the studio. */
  onOpenCamera: (index: number) => void;
  /** Problems with chosen files (format, size); shown and announced. */
  onProblems: (messages: string[]) => void;
  cameraAvailable: boolean;
}

const BULK_INPUT_ID = 'photo-bulk-input';

export function PoseSlots({
  slots,
  onPhoto,
  onRemove,
  onOpenCamera,
  onProblems,
  cameraAvailable,
}: PoseSlotsProps) {
  const [dragging, setDragging] = useState(false);
  const count = filledCount(slots);

  /** Fill empty slots in pose order, like the classic drop zone. */
  const assignFiles = (files: File[]) => {
    const problems: string[] = [];
    const empty = slots.flatMap((slot, index) => (slot ? [] : [index]));
    let next = 0;
    for (const file of files) {
      const problem = photoProblem(file);
      if (problem) {
        problems.push(problem);
        continue;
      }
      const index = empty[next];
      if (index === undefined) {
        problems.push(
          `All four poses already have a photo, so “${file.name}” was not added. Remove one first.`,
        );
        continue;
      }
      next++;
      onPhoto(index, file);
    }
    onProblems(problems);
  };

  // Dropping files is a pointer shortcut; "Choose photos" is the keyboard way to do the same.
  const dropZone = useRef<HTMLDivElement>(null);
  const assignLatest = useRef(assignFiles);
  useEffect(() => {
    assignLatest.current = assignFiles;
  });
  useEffect(() => {
    const zone = dropZone.current;
    if (!zone) return undefined;
    const over = (event: DragEvent) => {
      event.preventDefault();
      setDragging(true);
    };
    const leave = () => {
      setDragging(false);
    };
    const drop = (event: DragEvent) => {
      event.preventDefault();
      setDragging(false);
      assignLatest.current([...(event.dataTransfer?.files ?? [])]);
    };
    zone.addEventListener('dragenter', over);
    zone.addEventListener('dragover', over);
    zone.addEventListener('dragleave', leave);
    zone.addEventListener('drop', drop);
    return () => {
      zone.removeEventListener('dragenter', over);
      zone.removeEventListener('dragover', over);
      zone.removeEventListener('dragleave', leave);
      zone.removeEventListener('drop', drop);
    };
  }, []);

  return (
    <div className="flex flex-col gap-5">
      <div
        ref={dropZone}
        className={cn(
          'flex flex-col items-center gap-3 rounded-lg border-2 border-dashed border-border-2 bg-sunken px-4 py-6 text-center transition-colors',
          dragging && 'border-accent bg-accent-soft',
        )}
      >
        <ImagesSquareIcon aria-hidden="true" className="size-8 text-text-3" />
        <div>
          <p className="font-medium text-text">Drop up to 4 photos to fill the poses automatically</p>
          <p id="photo-requirements" className="mt-1 text-sm text-text-2">
            JPEG, PNG or WEBP, up to 25 MB each, exactly one face per photo.
          </p>
        </div>
        <label
          htmlFor={BULK_INPUT_ID}
          className="inline-flex h-10 cursor-pointer items-center gap-2 rounded-md border border-border-2 bg-raised px-4 font-medium text-text hover:bg-overlay has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent"
        >
          <UploadSimpleIcon aria-hidden="true" className="size-4" />
          Choose photos
          <input
            id={BULK_INPUT_ID}
            type="file"
            multiple
            accept="image/jpeg,image/png,image/webp"
            aria-describedby="photo-requirements"
            className="sr-only"
            onChange={(event) => {
              assignFiles([...(event.target.files ?? [])]);
              event.target.value = '';
            }}
          />
        </label>
      </div>

      <div className="flex items-center justify-between gap-3">
        <h3 className="text-md font-semibold text-text">Poses</h3>
        <Badge tone={count >= 3 ? 'success' : count >= 1 ? 'accent' : 'neutral'} aria-live="polite">
          {count} of 4 poses
        </Badge>
      </div>

      <ul className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        {POSE_SLOTS.map((slot) => {
          const photo = slots[slot.index];
          const inputId = slotInputId(slot.index);
          const hintId = `${inputId}-hint`;
          return (
            <li
              key={slot.pose}
              className={cn(
                'flex flex-col gap-3 rounded-lg border bg-surface p-3',
                photo ? 'border-success' : 'border-border',
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <div>
                  <p className="font-semibold text-text">
                    {slot.label}
                    {slot.index === 0 && (
                      <span className="ml-2 text-sm font-normal text-text-2">(recommended)</span>
                    )}
                  </p>
                  <p id={hintId} className="text-sm text-text-2">
                    {slot.short}
                  </p>
                </div>
                <Badge tone={photo ? 'success' : 'neutral'}>{photo ? 'Added' : 'Empty'}</Badge>
              </div>

              <div className="flex h-40 items-center justify-center overflow-hidden rounded-md bg-sunken">
                {photo ? (
                  <img
                    src={photo.previewUrl}
                    alt={`${slot.label} pose${photo.source === 'camera' ? ', from the camera' : `: ${photo.filename}`}`}
                    className="size-full object-cover"
                  />
                ) : (
                  <ImagesSquareIcon aria-hidden="true" className="size-8 text-text-3" />
                )}
              </div>

              <div className="flex flex-wrap gap-2">
                <label
                  htmlFor={inputId}
                  className="inline-flex h-8 cursor-pointer items-center gap-2 rounded-md border border-border-2 bg-raised px-3 text-sm font-medium text-text hover:bg-overlay has-[:focus-visible]:outline-2 has-[:focus-visible]:outline-offset-2 has-[:focus-visible]:outline-accent"
                >
                  <UploadSimpleIcon aria-hidden="true" className="size-4" />
                  {photo ? 'Replace' : 'Upload'}
                  <span className="sr-only"> {slot.label.toLowerCase()} photo</span>
                  <input
                    id={inputId}
                    type="file"
                    accept="image/jpeg,image/png,image/webp"
                    aria-describedby={hintId}
                    className="sr-only"
                    onChange={(event) => {
                      const file = event.target.files?.[0];
                      event.target.value = '';
                      if (!file) return;
                      const problem = photoProblem(file);
                      if (problem) onProblems([problem]);
                      else {
                        onProblems([]);
                        onPhoto(slot.index, file);
                      }
                    }}
                  />
                </label>
                {cameraAvailable && (
                  <Button
                    size="sm"
                    onClick={() => {
                      onOpenCamera(slot.index);
                    }}
                  >
                    <CameraIcon aria-hidden="true" />
                    Camera<span className="sr-only"> for the {slot.label.toLowerCase()} pose</span>
                  </Button>
                )}
                {photo && (
                  <IconButton
                    label={`Remove ${slot.label.toLowerCase()} photo`}
                    icon={<TrashIcon />}
                    className="ml-auto size-8"
                    onClick={() => {
                      onRemove(slot.index);
                    }}
                  />
                )}
              </div>
            </li>
          );
        })}
      </ul>
    </div>
  );
}
