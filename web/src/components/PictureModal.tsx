// The window for a project's icon and banner, one tab each. Drag a picture in, paste it (Ctrl+V) or choose a file, or
// use the drawn one and its colour; move the kept part by dragging it and zoom with the slider or the mouse wheel (the
// keyboard: arrow keys and + / -). The shape is fixed (a square icon, a banner four times as wide as it is tall); a
// small copy of the project's card shows the result as it will look. The browser crops, resizes and converts the
// picture to WebP so it fits the server's limits (lib/picture-crop.ts), and the server checks it again by its bytes
// (src/sudoo/projects/images.py). Someone who may not change the pictures sees them, the size hint and why, with no
// controls. The same window changes a person's own profile picture (`person`: a square, no drawn picture, the limits
// of ACCOUNT_PICTURE_* from GET /accounts/me/picture/limits, src/sudoo/account_pictures.py). Esc closes the window and focus goes back to the button that opened it (components/app/overlay.tsx).

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ImageUp } from "lucide-react";
import { useCallback, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { api, csrfHeaders } from "@/api/client";
import { keys } from "@/api/queries";
import type { Project } from "@/api/types";
import { Avatar } from "@/components/Avatar";
import { Button, Callout, Progress, Segmented } from "@/components/app/basics";
import { Modal, useToast } from "@/components/app/overlay";
import { currentSize, sizeHint } from "@/components/PictureHint";
import { ProjectBanner, ProjectIcon } from "@/components/ProjectArt";
import { useT } from "@/i18n";
import words from "@/i18n/pictures";
import { pathPart } from "@/lib/path-part";
import {
  CENTRED,
  type Crop,
  cropRect,
  dragCrop,
  drawn,
  encodeWithin,
  HINTS,
  HUES,
  isSoft,
  MAX_SOURCE_BYTES,
  OUTPUT,
  RATIO,
  tooSmall,
  ZOOM_MAX,
  zoomCrop,
} from "@/lib/picture-crop";
import { PICTURE_LIMIT, type PictureKind as Kind, pictureProblem } from "@/lib/project-art";

type Source = "upload" | "drawn";
type Phase = "idle" | "reading" | "processing" | "saving";
/** a picture read into memory, or an SVG icon sent as it is (shown from a data: address: the policy allows no blob:) */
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

const readAsDataUrl = (file: File) =>
  new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });

/** PUT the picture with its upload progress (fetch cannot report it); the server's problem detail on failure. */
function upload(url: string, body: Blob, onProgress: (percent: number) => void) {
  if (import.meta.env.MODE === "demo") {
    // the demo's backend answers fetch only (src/demo/transport.ts)
    return fetch(url, { method: "PUT", body }).then((answer) => {
      if (!answer.ok) throw new Error(answer.statusText || String(answer.status));
      onProgress(100);
    });
  }
  return new Promise<void>((resolve, reject) => {
    const request = new XMLHttpRequest();
    request.open("PUT", url);
    request.withCredentials = true;
    request.setRequestHeader("Content-Type", "application/octet-stream");
    request.setRequestHeader("Accept", "application/json");
    for (const [name, value] of Object.entries(csrfHeaders())) request.setRequestHeader(name, String(value));
    request.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(Math.round((event.loaded / event.total) * 100));
    };
    request.onload = () => {
      if (request.status >= 200 && request.status < 300) return resolve();
      let detail = request.statusText;
      try {
        detail = (JSON.parse(request.responseText) as { detail?: string }).detail ?? detail;
      } catch {
        // not JSON: the status text
      }
      reject(new Error(detail || String(request.status)));
    };
    request.onerror = () => reject(new Error(request.statusText || "network"));
    request.send(body);
  });
}

/** The first picture among pasted or dropped items. */
function firstPicture(list: DataTransfer | null): File | undefined {
  if (!list) return undefined;
  const files = Array.from(list.files ?? []);
  const found = files.find((f) => f.type.startsWith("image/")) ?? files[0];
  if (found) return found;
  for (const item of Array.from(list.items ?? [])) {
    if (item.kind === "file") {
      const file = item.getAsFile();
      if (file) return file;
    }
  }
  return undefined;
}

/** The person whose picture the window changes: the signed-in one (PUT /accounts/me/picture). */
export interface PersonTarget {
  name: string;
  display_name: string;
  picture_url?: string | null;
}

interface PersonLimits {
  enabled: boolean;
  max_kb: number;
  min_px: number;
  max_px: number;
  picture_url: string | null;
  picture: { width: number; height: number; bytes: number; media_type: string } | null;
}

export function PictureModal({
  project,
  person,
  kind: initialKind = "icon",
  canChange,
  onClose,
}: {
  project?: Project;
  person?: PersonTarget;
  kind?: Kind;
  canChange: boolean;
  onClose: () => void;
}) {
  const t = useT(words);
  const m = t.modal;
  const toast = useToast();
  const client = useQueryClient();
  const id = useId();
  const canvas = useRef<HTMLCanvasElement>(null);
  const cardCanvas = useRef<HTMLCanvasElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const crop = useRef<HTMLDivElement>(null);
  const [kind, setKind] = useState<Kind>(initialKind);
  const limits = useQuery({
    queryKey: ["account-picture-limits"],
    queryFn: () => api.get<PersonLimits>("/accounts/me/picture/limits"),
    enabled: !!person,
  });
  const name = person?.display_name ?? project?.name ?? "";
  const limitBytes = person ? (limits.data?.max_kb ?? 512) * 1024 : PICTURE_LIMIT[kind];
  const minPixels = person ? (limits.data?.min_px ?? 64) : HINTS[kind].min.width;
  const maxPixels = person ? (limits.data?.max_px ?? 1024) : OUTPUT[kind].width;
  const [source, setSource] = useState<Source>("upload");
  const [picked, setPicked] = useState<Picked | null>(null);
  const [area, setArea] = useState<Crop>(CENTRED);
  const [hue, setHue] = useState<number | null>(null);
  const [phase, setPhase] = useState<Phase>("idle");
  const [percent, setPercent] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);

  const bitmap = picked && "bitmap" in picked ? picked.bitmap : null;
  const svg = picked && "svg" in picked ? picked : null;
  const size = bitmap ? { width: bitmap.width, height: bitmap.height } : null;
  const soft = useMemo(() => (size ? isSoft(size, kind, area) : false), [size, kind, area]);
  const ready = source === "drawn" || picked !== null;
  const busy = phase !== "idle";

  // another tab starts again: its own shape, nothing chosen
  const switchKind = (next: Kind) => {
    if (busy || next === kind) return;
    setKind(next);
    setPicked(null);
    setArea(CENTRED);
    setSource("upload");
    setError(null);
  };

  // the preview is the saved picture itself, at a smaller size; the card's copy is smaller still
  useEffect(() => {
    for (const [target, scale] of [
      [canvas.current, 0.5],
      [cardCanvas.current, 0.25],
    ] as const) {
      if (!target || svg) continue;
      if (source === "drawn") paint(target, kind, scale, { name, hue });
      else if (bitmap) paint(target, kind, scale, { bitmap, crop: area });
      else target.getContext("2d")?.clearRect(0, 0, target.width, target.height);
    }
  }, [source, bitmap, svg, area, hue, kind, name]);

  useEffect(
    () => () => {
      if (picked && "bitmap" in picked) picked.bitmap.close();
    },
    [picked],
  );

  const choose = useCallback(
    async (file: File | undefined) => {
      if (!file || !canChange) return;
      setError(null);
      setSource("upload");
      // a big photo is fine: it is resized here, and what is sent is checked against the limit (an SVG is sent as is)
      if (pictureProblem(kind, { size: 0, type: file.type }) === "wrongType") return setError(t.wrongType);
      if (file.size > MAX_SOURCE_BYTES) return setError(m.tooBigFile(MAX_SOURCE_BYTES / 1024 / 1024));
      setPhase("reading");
      try {
        if (file.type === "image/svg+xml") {
          // an SVG icon is sent as it is; the server refuses one that could run or load anything
          if (kind !== "icon") return setError(t.wrongType);
          if (file.size > limitBytes)
            return setError(t.tooBig(person ? m.pictureWord : t.icon.toLowerCase(), limitBytes / 1024));
          setPicked({ name: file.name, svg: file, url: await readAsDataUrl(file) });
        } else {
          const read = await createImageBitmap(file);
          if (person ? Math.min(read.width, read.height) < minPixels : tooSmall(read, kind)) {
            const min = person ? { width: minPixels, height: minPixels } : HINTS[kind].min;
            setError(m.tooSmall(read.width, read.height, min.width, min.height));
            read.close();
            return;
          }
          setPicked({ name: file.name, bitmap: read });
          setArea(CENTRED);
        }
      } catch {
        setError(m.cannotRead);
      } finally {
        setPhase("idle");
      }
    },
    [canChange, kind, m, t, person, limitBytes, minPixels],
  );

  // Ctrl+V anywhere in the window pastes a picture
  useEffect(() => {
    if (!canChange) return;
    const onPaste = (event: ClipboardEvent) => {
      const file = firstPicture(event.clipboardData);
      if (!file) return;
      event.preventDefault();
      void choose(file);
    };
    document.addEventListener("paste", onPaste);
    return () => document.removeEventListener("paste", onPaste);
  }, [canChange, choose]);

  // the mouse wheel zooms the kept part (a listener that may prevent the page from scrolling)
  useEffect(() => {
    const target = crop.current;
    if (!target || !bitmap) return;
    const onWheel = (event: WheelEvent) => {
      event.preventDefault();
      setArea((now) => zoomCrop(now, Math.exp(-event.deltaY * 0.0015)));
    };
    target.addEventListener("wheel", onWheel, { passive: false });
    return () => target.removeEventListener("wheel", onWheel);
  }, [bitmap]);

  // dragging moves the kept part; the picture follows the pointer
  const drag = useRef<{ x: number; y: number; pointer: number } | null>(null);
  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (!bitmap || busy) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    drag.current = { x: event.clientX, y: event.clientY, pointer: event.pointerId };
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    const start = drag.current;
    if (!start || !size || start.pointer !== event.pointerId) return;
    const shown = event.currentTarget.getBoundingClientRect().width;
    const dx = event.clientX - start.x;
    const dy = event.clientY - start.y;
    drag.current = { ...start, x: event.clientX, y: event.clientY };
    // in a right-to-left page the pointer still moves on the screen's own axes
    setArea((now) => dragCrop(size, kind, now, dx, dy, shown));
  };
  const onPointerUp = () => {
    drag.current = null;
  };
  const onCropKey = (event: KeyboardEvent<HTMLDivElement>) => {
    if (!size) return;
    const step = event.shiftKey ? 40 : 10;
    const shown = event.currentTarget.getBoundingClientRect().width || 200;
    const moves: Record<string, [number, number]> = {
      ArrowLeft: [step, 0],
      ArrowRight: [-step, 0],
      ArrowUp: [0, step],
      ArrowDown: [0, -step],
    };
    if (event.key in moves) {
      event.preventDefault();
      const [dx, dy] = moves[event.key]!;
      setArea((now) => dragCrop(size, kind, now, dx, dy, shown));
    } else if (event.key === "+" || event.key === "=") {
      event.preventDefault();
      setArea((now) => zoomCrop(now, 1.1));
    } else if (event.key === "-" || event.key === "_") {
      event.preventDefault();
      setArea((now) => zoomCrop(now, 1 / 1.1));
    }
  };

  // a new picture shows wherever the person is: every list of people asks again
  const refreshPeople = () => client.invalidateQueries();

  const removeOwn = async () => {
    setError(null);
    setPhase("saving");
    try {
      await api.del("/accounts/me/picture");
      await refreshPeople();
      toast("success", m.removed);
      onClose();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : m.failed);
      setPhase("idle");
    }
  };

  const save = async () => {
    setError(null);
    try {
      let body: Blob;
      if (svg) body = svg.svg;
      else {
        setPhase("processing");
        const work = document.createElement("canvas");
        const cap = Math.min(1, maxPixels / OUTPUT[kind].width);
        const found = await encodeWithin(limitBytes, kind, async (quality, scale) =>
          paint(work, kind, Math.min(scale, cap), source === "drawn" ? { name, hue } : { bitmap: bitmap!, crop: area })
            ? toBlob(work, quality)
            : null,
        );
        if (!found) throw new Error(m.cannotFit(limitBytes / 1024));
        if (found.blob.type !== "image/webp" && found.blob.type !== "image/png" && found.blob.type !== "image/jpeg")
          throw new Error(m.cannotEncode);
        body = found.blob;
      }
      setPhase("saving");
      setPercent(0);
      if (person) {
        await upload("/api/v1/accounts/me/picture", body, setPercent);
        await refreshPeople();
      } else {
        await upload(`/api/v1/projects/${pathPart(project!.id)}/images/${pathPart(kind)}`, body, setPercent);
        await Promise.all([
          client.invalidateQueries({ queryKey: keys.project(project!.id) }),
          client.invalidateQueries({ queryKey: keys.projects }),
        ]);
      }
      toast("success", m.saved);
      onClose();
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : m.failed);
      setPhase("idle");
      setPercent(null);
    }
  };

  const shape = kind === "icon" ? m.shapeIcon : m.shapeBanner;
  const hasOwn = !!(limits.data?.picture_url ?? person?.picture_url);
  const phaseText = {
    idle: "",
    reading: m.reading,
    processing: m.processing,
    saving: percent === null ? m.saving : m.uploading(percent),
  }[phase];
  const hintId = `${id}-hint`;
  const editing = canChange && ready;

  /** the small card: the picture being made in its place, the other one as it is now */
  const cardPreview = () => (
    <figure className="picture-card" aria-label={m.cardPreview}>
      <figcaption className="small muted">{m.cardPreview}</figcaption>
      <div className="picture-card-body" aria-hidden>
        <div className="picture-card-banner">
          {kind === "banner" && editing && !svg ? <canvas ref={cardCanvas} /> : <ProjectBanner project={project!} />}
        </div>
        <div className="picture-card-head">
          <span className="picture-card-icon">
            {kind === "icon" && editing ? (
              svg ? (
                <img src={svg.url} alt="" />
              ) : (
                <canvas ref={cardCanvas} />
              )
            ) : (
              <ProjectIcon project={project!} size="lg" />
            )}
          </span>
          <bdi className="truncate">{project!.name}</bdi>
        </div>
      </div>
    </figure>
  );

  /** a person's small preview: the avatar as it will look next to their name */
  const personPreview = (
    <figure className="picture-card" aria-label={m.avatarPreview}>
      <figcaption className="small muted">{m.avatarPreview}</figcaption>
      <div className="picture-person" aria-hidden>
        <span className="avatar picture-person-avatar">
          {editing && !svg ? <canvas ref={cardCanvas} /> : null}
          {editing && svg ? <img src={svg.url} alt="" /> : null}
          {!editing ? <Avatar name={name} picture={limits.data?.picture_url ?? person?.picture_url} size={48} /> : null}
        </span>
        <bdi className="truncate">{name}</bdi>
      </div>
    </figure>
  );

  return (
    <Modal
      title={person ? m.titleAvatar : kind === "icon" ? m.titleIcon : m.titleBanner}
      description={m.shape(shape)}
      onClose={onClose}
      wide
      footer={
        canChange ? (
          <>
            {person && hasOwn && (
              <Button variant="ghost" onClick={() => void removeOwn()} disabled={busy}>
                {m.removePicture}
              </Button>
            )}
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
        {!person && (
          <Segmented<Kind>
            value={kind}
            onChange={switchKind}
            options={[
              { value: "icon", label: t.icon },
              { value: "banner", label: t.banner },
            ]}
          />
        )}
        <p className="small muted" id={hintId}>
          {person
            ? `${m.personHint(limits.data?.min_px ?? 64, limits.data?.max_px ?? 1024, (limits.data?.max_kb ?? 512) / 1024 >= 1 ? `${(limits.data?.max_kb ?? 512) / 1024} MB` : `${limits.data?.max_kb ?? 512} KB`)} ${currentSize(t, limits.data?.picture)}`
            : `${sizeHint(t, kind)} ${currentSize(t, project!.image_details?.[kind])}`}
          {canChange && !person && kind === "icon" ? ` ${m.hintSvg}` : ""}
        </p>
        <div className="picture-now">
          <span className="small muted">{m.current}</span>
          {person ? (
            <Avatar name={name} picture={limits.data?.picture_url ?? person.picture_url} size={64} />
          ) : kind === "icon" ? (
            <ProjectIcon project={project!} size="lg" />
          ) : (
            <div className="picture-banner-now">
              <ProjectBanner project={project!} />
            </div>
          )}
        </div>
        {!canChange ? (
          <Callout tone="info">{t.readOnlyNote}</Callout>
        ) : (
          <>
            {!person && (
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
            )}
            {source === "upload" ? (
              <div
                className="picture-drop"
                data-over={over || undefined}
                onDragOver={(event) => {
                  event.preventDefault();
                  event.dataTransfer.dropEffect = "copy";
                  setOver(true);
                }}
                onDragLeave={() => setOver(false)}
                onDrop={(event) => {
                  event.preventDefault();
                  setOver(false);
                  void choose(firstPicture(event.dataTransfer));
                }}
              >
                <ImageUp aria-hidden />
                <span className="small">{over ? m.dropOver : m.drop}</span>
                <Button size="sm" disabled={busy} onClick={() => fileInput.current?.click()} aria-describedby={hintId}>
                  {m.choose}
                </Button>
                <input
                  ref={fileInput}
                  id={`${id}-file`}
                  type="file"
                  hidden
                  tabIndex={-1}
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
                {picked && <span className="small muted">{m.chosen(picked.name)}</span>}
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
                    style={{ background: drawn(name, option.hue).icon }}
                    onClick={() => setHue(option.hue)}
                    disabled={busy}
                  />
                ))}
              </div>
            )}
            <div className="picture-work">
              <div
                ref={crop}
                className="picture-preview"
                style={{ aspectRatio: String(RATIO[kind]) }}
                data-movable={(bitmap && source === "upload") || undefined}
                tabIndex={bitmap && source === "upload" ? 0 : undefined}
                role={bitmap && source === "upload" ? "group" : undefined}
                aria-label={bitmap && source === "upload" ? m.cropLabel : undefined}
                onPointerDown={source === "upload" ? onPointerDown : undefined}
                onPointerMove={source === "upload" ? onPointerMove : undefined}
                onPointerUp={onPointerUp}
                onPointerCancel={onPointerUp}
                onKeyDown={source === "upload" ? onCropKey : undefined}
              >
                {svg && source === "upload" ? (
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
              {person ? personPreview : cardPreview()}
            </div>
            {bitmap && source === "upload" && (
              <>
                <p className="xsmall faint">{m.dragHelp}</p>
                <label className="small picture-slider">
                  <span>{m.zoom}</span>
                  <input
                    type="range"
                    min={1}
                    max={ZOOM_MAX}
                    step={0.05}
                    value={area.zoom}
                    disabled={busy}
                    onChange={(event) => setArea({ ...area, zoom: Number(event.target.value) })}
                  />
                </label>
              </>
            )}
            {soft && source === "upload" && <Callout tone="warning">{m.soft}</Callout>}
            <div aria-live="polite" className="picture-status">
              {busy && (
                <>
                  <span className="small">{phaseText}</span>
                  <Progress value={phase === "saving" && percent !== null ? percent : null} />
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
