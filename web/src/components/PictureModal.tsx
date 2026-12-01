// The window for a project's icon or banner: choose a file (or a drawn picture and its colour), see the part that is
// kept and how it will look, then save. The shape is fixed (a square icon, a banner four times as wide as it is tall);
// the browser crops, resizes and converts the picture to WebP before sending it (lib/picture-crop.ts), and the server
// checks it again by its bytes (src/sudoo/projects/images.py). Someone who may not change it sees the pictures, the
// limits and why, with no controls. Everything is reachable with the keyboard: the part kept is set with sliders.

import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useId, useMemo, useRef, useState } from "react";
import { ApiError, csrfHeaders, errorText } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Button, Callout, Progress, Segmented } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { ProjectBanner, ProjectIcon } from "@/components/ProjectArt";
import { useT } from "@/i18n";
import words from "@/i18n/pictures";
import {
  CENTRED,
  type Crop,
  cropRect,
  drawn,
  encodeWithin,
  HINTS,
  HUES,
  isSoft,
  OUTPUT,
  RATIO,
} from "@/lib/picture-crop";
import { PICTURE_LIMIT, type PictureKind as Kind, pictureProblem } from "@/lib/project-art";

type Source = "upload" | "drawn";
type Phase = "idle" | "reading" | "processing" | "saving";
type Picked = { name: string; bitmap: ImageBitmap } | { name: string; svg: File; url: string };

/** A canvas holding the picture as it will be saved: the kept part of the file, or the drawn one. */
function paint(
  canvas: HTMLCanvasElement,
  kind: Kind,
  scale: number,
  what: { bitmap: ImageBitmap; crop: Crop } | { name: string; hue: number | null },
) {
  const width = Math.round(OUTPUT[kind].width * scale);
  const height = Math.round(OUTPUT[kind].height * scale);
  canvas.width = width;
  canvas.height = height;
  const context = canvas.getContext("2d");
  if (!context) return false;
  context.clearRect(0, 0, width, height);
  if ("bitmap" in what) {
    const { sx, sy, sw, sh } = cropRect({ width: what.bitmap.width, height: what.bitmap.height }, kind, what.crop);
    context.imageSmoothingQuality = "high";
    context.drawImage(what.bitmap, sx, sy, sw, sh, 0, 0, width, height);
    return true;
  }
  const colours = drawn(what.name, what.hue);
  if (kind === "icon") {
    context.fillStyle = colours.icon;
    context.fillRect(0, 0, width, height);
    context.fillStyle = "#ffffff";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.font = `600 ${Math.round(height * 0.4)}px system-ui, sans-serif`;
    context.fillText(colours.initials, width / 2, height / 2);
  } else {
    const gradient = context.createLinearGradient(0, 0, width, height);
    gradient.addColorStop(0, colours.from);
    gradient.addColorStop(1, colours.to);
    context.fillStyle = gradient;
    context.fillRect(0, 0, width, height);
  }
  return true;
}

const toBlob = (canvas: HTMLCanvasElement, quality: number) =>
  new Promise<Blob | null>((resolve) => canvas.toBlob(resolve, "image/webp", quality));

export function PictureModal({
  project,
  kind,
  canChange,
  onClose,
}: {
  project: Project;
  kind: Kind;
  canChange: boolean;
  onClose: () => void;
}) {
  const t = useT(words);
  const m = t.modal;
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const canvas = useRef<HTMLCanvasElement>(null);
  const [source, setSource] = useState<Source>("upload");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [crop, setCrop] = useState<Crop>(CENTRED);
  const [hue, setHue] = useState<number | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [error, setError] = useState<string | null>(null);

  const bitmap = picked && "bitmap" in picked ? picked.bitmap : null;
  const svg = picked && "svg" in picked ? picked : null;
  const soft = useMemo(
    () => (bitmap ? isSoft({ width: bitmap.width, height: bitmap.height }, kind, crop) : false),
    [bitmap, kind, crop],
  );
  const ready = source === "drawn" || picked !== null;

  // the preview is the saved picture itself, at a smaller size
  useEffect(() => {
    const target = canvas.current;
    if (!target || svg) return;
    if (source === "drawn") paint(target, kind, 0.5, { name: project.name, hue });
    else if (bitmap) paint(target, kind, 0.5, { bitmap, crop });
    else target.getContext("2d")?.clearRect(0, 0, target.width, target.height);
  }, [source, bitmap, svg, crop, hue, kind, project.name]);

  useEffect(
    () => () => {
      if (picked && "bitmap" in picked) picked.bitmap.close();
      if (picked && "url" in picked) URL.revokeObjectURL(picked.url);
    },
    [picked],
  );

  const choose = async (file: File | undefined) => {
    if (!file) return;
    setError(null);
    // a big photo is fine: it is resized here, and what is sent is checked against the limit (an SVG is sent as it is)
    if (pictureProblem(kind, { size: 0, type: file.type }) === "wrongType") return setError(t.wrongType);
    if (file.size > 30 * 1024 * 1024) return setError(m.cannotRead);
    setPhase("reading");
    try {
      if (file.type === "image/svg+xml") {
        // an SVG icon is sent as it is; the server refuses one that could run or load anything
        if (kind !== "icon") return setError(t.wrongType);
        if (file.size > PICTURE_LIMIT.icon) return setError(t.tooBig(t.icon.toLowerCase(), PICTURE_LIMIT.icon / 1024));
        setPicked({ name: file.name, svg: file, url: URL.createObjectURL(file) });
      } else {
        setPicked({ name: file.name, bitmap: await createImageBitmap(file) });
        setCrop(CENTRED);
      }
    } catch {
      setError(m.cannotRead);
    } finally {
      setPhase("idle");
    }
  };

  const save = async () => {
    setError(null);
    try {
      let body: Blob | File;
      if (svg) body = svg.svg;
      else {
        setPhase("processing");
        const work = document.createElement("canvas");
        const found = await encodeWithin(PICTURE_LIMIT[kind], kind, async (quality, scale) =>
          paint(work, kind, scale, source === "drawn" ? { name: project.name, hue } : { bitmap: bitmap!, crop })
            ? toBlob(work, quality)
            : null,
        );
        if (!found) throw new Error(m.cannotFit(PICTURE_LIMIT[kind] / 1024));
        if (found.blob.type !== "image/webp" && found.blob.type !== "image/png" && found.blob.type !== "image/jpeg")
          throw new Error(m.cannotEncode);
        body = found.blob;
      }
      setPhase("saving");
      const response = await fetch(`/api/v1/projects/${project.id}/images/${kind}`, {
        method: "PUT",
        headers: { "Content-Type": "application/octet-stream", Accept: "application/json", ...csrfHeaders() },
        credentials: "same-origin",
        body,
      });
      const json = await response.json().catch(() => ({}));
      if (!response.ok) throw new ApiError(response.status, json.detail ?? response.statusText);
      await Promise.all([
        client.invalidateQueries({ queryKey: keys.project(project.id) }),
        client.invalidateQueries({ queryKey: keys.projects }),
      ]);
      toast("success", m.saved);
      onClose();
    } catch (failure) {
      setError(failure instanceof Error && !(failure instanceof ApiError) ? failure.message : errorText(failure));
      setPhase("idle");
    }
  };

  const hint = HINTS[kind];
  const busy = phase !== "idle";
  const shape = kind === "icon" ? m.shapeIcon : m.shapeBanner;
  const phaseText = { idle: "", reading: m.reading, processing: m.processing, saving: m.saving }[phase];

  return (
    <Modal
      title={kind === "icon" ? m.titleIcon : m.titleBanner}
      description={m.shape(shape)}
      onClose={onClose}
      wide
      footer={
        canChange ? (
          <>
            <Button variant="ghost" onClick={onClose} disabled={phase === "saving"}>
              {m.cancel}
            </Button>
            <Button variant="primary" onClick={() => void save()} disabled={!ready || busy} loading={busy}>
              {m.save}
            </Button>
          </>
        ) : (
          <Button onClick={onClose}>{m.close}</Button>
        )
      }
    >
      <div className="picture-modal stack" data-kind={kind}>
        <p className="small muted">
          {m.hint(hint.kb, hint.formats.join(", "), hint.min.width, hint.min.height)}
          {kind === "icon" ? ` ${m.hintSvg}` : ""}
        </p>
        <div className="picture-now">
          <span className="small muted">{m.current}</span>
          {kind === "icon" ? (
            <ProjectIcon project={project} size="lg" />
          ) : (
            <div className="picture-banner-now">
              <ProjectBanner project={project} />
            </div>
          )}
        </div>
        {!canChange ? (
          <Callout tone="info">{t.readOnlyNote}</Callout>
        ) : (
          <>
            <fieldset className="picture-source" disabled={busy}>
              <legend className="small">{m.source}</legend>
              <Segmented<Source>
                value={source}
                onChange={setSource}
                options={[
                  { value: "upload", label: m.sourceUpload },
                  { value: "drawn", label: m.sourceDrawn },
                ]}
              />
            </fieldset>
            {source === "upload" ? (
              <div className="stack">
                <label htmlFor={`${id}-file`} className="small">
                  {m.choose}
                </label>
                <input
                  id={`${id}-file`}
                  type="file"
                  disabled={busy}
                  accept={
                    kind === "icon"
                      ? "image/png,image/jpeg,image/webp,image/svg+xml"
                      : "image/png,image/jpeg,image/webp"
                  }
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = "";
                    void choose(file);
                  }}
                />
                {picked && <p className="small muted">{m.chosen(picked.name)}</p>}
              </div>
            ) : (
              <div role="radiogroup" aria-label={m.colour} className="picture-colours">
                <button
                  type="button"
                  role="radio"
                  aria-checked={hue === null}
                  className="picture-swatch auto"
                  onClick={() => setHue(null)}
                  disabled={busy}
                >
                  {m.colourAuto}
                </button>
                {HUES.map((option) => (
                  <button
                    key={option.id}
                    type="button"
                    role="radio"
                    aria-checked={hue === option.hue}
                    aria-label={m.colours[option.id as keyof typeof m.colours]}
                    title={m.colours[option.id as keyof typeof m.colours]}
                    className="picture-swatch"
                    style={{ background: drawn(project.name, option.hue).icon }}
                    onClick={() => setHue(option.hue)}
                    disabled={busy}
                  />
                ))}
              </div>
            )}
            <div className="picture-preview" style={{ aspectRatio: String(RATIO[kind]) }}>
              {svg ? (
                <img src={svg.url} alt={m.preview} />
              ) : (
                <canvas
                  ref={canvas}
                  role="img"
                  aria-label={ready ? m.preview : m.previewNone}
                  data-empty={!ready || undefined}
                />
              )}
              {!ready && <span className="small muted picture-empty">{m.previewNone}</span>}
            </div>
            {bitmap && source === "upload" && (
              <div className="picture-sliders">
                {(
                  [
                    ["zoom", m.zoom, 1, 4, 0.05],
                    ["x", m.moveX, 0, 1, 0.01],
                    ["y", m.moveY, 0, 1, 0.01],
                  ] as const
                ).map(([field, label, min, max, step]) => (
                  <label key={field} className="small picture-slider">
                    <span>{label}</span>
                    <input
                      type="range"
                      min={min}
                      max={max}
                      step={step}
                      value={crop[field]}
                      disabled={busy}
                      onChange={(event) => setCrop({ ...crop, [field]: Number(event.target.value) })}
                    />
                  </label>
                ))}
              </div>
            )}
            {soft && <Callout tone="warning">{m.soft}</Callout>}
            <div aria-live="polite" className="picture-status">
              {busy && (
                <>
                  <span className="small">{phaseText}</span>
                  <Progress value={null} />
                </>
              )}
              {error && <Callout tone="danger">{error}</Callout>}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
