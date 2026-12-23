// The falling things, each drawn once on a small canvas and then only copied, which is what keeps a frame cheap.
// The shapes are our own drawings.

import { rgba } from "./random";
import type { Layer, Theme } from "./types";

export type Sprite = HTMLCanvasElement | HTMLImageElement;

/** The sprites of a layer in a theme, one per colour (or the package's picture). `dpr`: the screen's pixels. */
export function spritesFor(
  layer: Layer,
  theme: Theme,
  dpr: number,
  images: ReadonlyMap<string, HTMLImageElement>,
): Sprite[] {
  if (layer.shape === "image") {
    const picture = images.get(layer.image ?? "");
    return picture ? [picture] : [];
  }
  const px = Math.max(8, Math.ceil(layer.size[1] * dpr));
  return (layer.colours?.[theme] ?? []).map((colour) => drawShape(layer.shape, colour, px));
}

function drawShape(shape: Layer["shape"], colour: string, px: number): HTMLCanvasElement {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = px;
  const q = canvas.getContext("2d");
  if (!q) return canvas;
  q.translate(px / 2, px / 2);
  q.scale(px / 2, px / 2); // from here on the drawing goes from -1 to 1
  q.fillStyle = q.strokeStyle = colour;
  q.lineCap = "round";
  if (shape === "dot") {
    const soft = q.createRadialGradient(0, 0, 0, 0, 0, 1);
    soft.addColorStop(0, rgba(colour, 1));
    soft.addColorStop(0.35, rgba(colour, 0.8));
    soft.addColorStop(1, rgba(colour, 0));
    q.fillStyle = soft;
    q.fillRect(-1, -1, 2, 2);
  } else if (shape === "flake") {
    q.lineWidth = 0.13;
    for (let arm = 0; arm < 6; arm++) {
      q.beginPath();
      q.moveTo(0, 0);
      q.lineTo(0, -0.88);
      for (const side of [-1, 1]) {
        q.moveTo(0, -0.5);
        q.lineTo(side * 0.24, -0.72);
      }
      q.stroke();
      q.rotate(Math.PI / 3);
    }
  } else if (shape === "leaf") {
    leaf(q, colour);
  } else if (shape === "petal") {
    const soft = q.createLinearGradient(0, -0.9, 0, 0.9);
    soft.addColorStop(0, rgba(colour, 0.7));
    soft.addColorStop(1, colour);
    q.fillStyle = soft;
    q.beginPath();
    q.moveTo(0, 0.9);
    q.bezierCurveTo(-0.95, 0.25, -0.7, -0.75, -0.16, -0.86);
    q.quadraticCurveTo(0, -0.62, 0.16, -0.86);
    q.bezierCurveTo(0.7, -0.75, 0.95, 0.25, 0, 0.9);
    q.fill();
  } else if (shape === "streak") {
    const fade = q.createLinearGradient(0, -1, 0, 1);
    fade.addColorStop(0, rgba(colour, 0));
    fade.addColorStop(1, colour);
    q.strokeStyle = fade;
    q.lineWidth = Math.max(0.05, 2.2 / px);
    q.beginPath();
    q.moveTo(0, -0.95);
    q.lineTo(0, 0.95);
    q.stroke();
  } else if (shape === "star") {
    q.beginPath();
    for (let point = 0; point < 10; point++) {
      const angle = (point * Math.PI) / 5 - Math.PI / 2;
      const reach = point % 2 ? 0.42 : 0.95;
      q.lineTo(Math.cos(angle) * reach, Math.sin(angle) * reach);
    }
    q.closePath();
    q.fill();
  }
  return canvas;
}

/** A pointed oval leaf, a little bent, with its stem and veins cut in lighter lines. */
function leaf(q: CanvasRenderingContext2D, colour: string) {
  q.lineWidth = 0.09;
  q.beginPath();
  q.moveTo(0.1, 0.55);
  q.quadraticCurveTo(0.04, 0.8, -0.1, 0.96);
  q.stroke();
  const shade = q.createLinearGradient(-0.6, 0, 0.6, 0);
  shade.addColorStop(0, colour);
  shade.addColorStop(0.5, colour);
  shade.addColorStop(1, rgba(colour, 0.78));
  q.fillStyle = shade;
  q.beginPath();
  q.moveTo(0.1, 0.62);
  q.bezierCurveTo(-0.62, 0.5, -0.72, -0.28, -0.02, -0.95);
  q.bezierCurveTo(0.68, -0.4, 0.74, 0.38, 0.1, 0.62);
  q.fill();
  q.strokeStyle = "rgba(255,255,255,0.34)";
  q.lineWidth = 0.05;
  q.beginPath();
  q.moveTo(0.1, 0.6);
  q.quadraticCurveTo(0.1, -0.1, -0.02, -0.8);
  for (const y of [0.3, 0.02, -0.26]) {
    q.moveTo(0.09, y + 0.1);
    q.lineTo(-0.3, y - 0.14);
    q.moveTo(0.09, y + 0.1);
    q.lineTo(0.38, y - 0.12);
  }
  q.stroke();
}
