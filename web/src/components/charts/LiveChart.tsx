// The live charts: Chart.js lines over the last hour, updated in place as each sample arrives on the event stream.
// A new sample glides in (the line moves continuously instead of jumping); colours come from the design tokens and
// follow the theme.

import {
  Chart,
  Decimation,
  Filler,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
  type ChartDataset,
  type ScriptableContext,
} from "chart.js";
import { useEffect, useRef } from "react";
import { useSeen } from "@/lib/seen";
import { getLocale, useT } from "@/i18n";
import charts from "@/i18n/charts";
import { shortDay, time } from "@/lib/format";
import { alpha, token, useThemeVersion } from "./theme";

Chart.register(LineController, LineElement, PointElement, LinearScale, Filler, Tooltip, Decimation);

export interface Series {
  label: string;
  values: (number | null)[];
  /** a custom property of the design tokens, like "--brand" */
  color: string;
  fill?: boolean;
}

// the time axis reads left to right, oldest first, in Arabic too (as on the account site); only the words change
const clock = (seconds: number, withSeconds = false) => time(new Date(seconds * 1000), withSeconds);

/** Seconds on the axis while the chart covers only a few minutes, so the labels differ. */
const short = (t: number[]) => t.length > 1 && t[t.length - 1]! - t[0]! < 600;
/** Dates on the axis, and in the tooltip, once the chart covers more than a day. */
const days = (t: number[]) => t.length > 1 && t[t.length - 1]! - t[0]! > 86400;
const label = (seconds: number, t: number[], tooltip = false) =>
  days(t) ? shortDay(new Date(seconds * 1000), tooltip) : clock(seconds, tooltip || short(t));

export function LiveChart({
  t,
  series,
  format,
  max,
  height = 280,
  gaps = false,
}: {
  t: number[];
  series: Series[];
  format: (value: number) => string;
  max?: number;
  height?: number;
  /** break the line at empty figures (a time the panel did not measure) instead of drawing across */
  gaps?: boolean;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const chart = useRef<Chart<"line"> | null>(null);
  const theme = useThemeVersion();
  const seen = useSeen(canvas); // created when it comes near the viewport (lib/seen.ts)
  const latest = useRef({ t, series, format, gaps });
  latest.current = { t, series, format, gaps };
  const drawn = useRef<unknown[]>([]); // the data the chart was created with: not drawn a second time
  const words = useT(charts);

  const datasets = (): ChartDataset<"line">[] =>
    latest.current.series.map((s, index) => {
      const color = token(s.color) || "#714b67";
      return {
        label: s.label,
        data: latest.current.t.map((x, i) => ({ x, y: s.values[i] ?? null })) as never,
        borderColor: color,
        borderWidth: index === 0 ? 2 : 1.5,
        pointRadius: 0,
        // fixed point colours: otherwise each of the hour's points asks the gradient function below for its own
        pointBackgroundColor: color,
        pointBorderColor: color,
        pointHoverRadius: 4,
        pointHoverBackgroundColor: color,
        pointHoverBorderColor: token("--surface"),
        pointHoverBorderWidth: 2,
        tension: 0.35,
        spanGaps: !latest.current.gaps,
        fill: s.fill ? "origin" : false,
        backgroundColor: (context: ScriptableContext<"line">) => {
          const area = context.chart.chartArea;
          if (!area) return alpha(color, 0.12);
          const gradient = context.chart.ctx.createLinearGradient(0, area.top, 0, area.bottom);
          gradient.addColorStop(0, alpha(color, 0.18));
          gradient.addColorStop(1, alpha(color, 0));
          return gradient;
        },
      };
    });

  // create (again when the theme changes)
  useEffect(() => {
    if (!canvas.current || !seen) return;
    const muted = token("--text-3");
    const mono = token("--mono") || "monospace";
    chart.current = new Chart<"line">(canvas.current, {
      type: "line",
      data: { datasets: datasets() },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false, // the points are given as {x, y} already, in time order
        normalized: true,
        animation: false, // drawn at once; new samples glide in (below)
        interaction: { mode: "index", intersect: false },
        scales: {
          x: {
            type: "linear",
            bounds: "data", // the line reaches both edges: the oldest and the newest sample
            grid: { display: false },
            border: { display: false },
            ticks: {
              color: muted,
              font: { family: mono, size: 11 },
              maxTicksLimit: 6,
              includeBounds: false, // no squeezed labels at the edges
              maxRotation: 0,
              callback: (v) => label(Number(v), latest.current.t),
            },
          },
          y: {
            beginAtZero: true,
            suggestedMax: max,
            grid: { color: token("--series-grid") },
            border: { display: false },
            ticks: {
              color: muted,
              font: { family: mono, size: 11 },
              maxTicksLimit: 5,
              callback: (v) => latest.current.format(Number(v)),
            },
          },
        },
        plugins: {
          legend: { display: false },
          // an hour of samples: drawn from at most 360 points that keep its shape (LTTB), about one per 2 pixels;
          // not for a broken line (a longer range, a few hundred points at most): its empty points would be lost
          decimation: { enabled: !gaps, algorithm: "lttb", samples: 360, threshold: 360 },
          tooltip: {
            backgroundColor: token("--text"),
            titleColor: token("--bg"),
            bodyColor: token("--bg"),
            titleFont: { family: mono, size: 11, weight: "normal" },
            bodyFont: { size: 12 },
            padding: 10,
            cornerRadius: 8,
            boxWidth: 8,
            boxHeight: 2,
            rtl: getLocale() === "ar",
            textDirection: getLocale() === "ar" ? "rtl" : "ltr",
            callbacks: {
              title: (items) => label(Number(items[0]?.parsed.x ?? 0), latest.current.t, true),
              label: (item) =>
                ` ${item.dataset.label}: ${item.parsed.y == null ? "—" : latest.current.format(item.parsed.y)}`,
            },
          },
        },
      },
    });
    chart.current.options.animation = { duration: 300, easing: "easeOutQuart" };
    drawn.current = [latest.current.t, latest.current.series];
    return () => {
      chart.current?.destroy();
      chart.current = null;
    };
  }, [theme, max, seen, gaps]); // eslint-disable-line react-hooks/exhaustive-deps

  // new samples: change the data in place; the existing points glide to their new places
  useEffect(() => {
    const current = chart.current;
    if (!current || (drawn.current[0] === t && drawn.current[1] === series)) return;
    // the first figures (the hour's history arriving) appear at once; later samples glide in
    const first = !current.data.datasets.some((dataset) => dataset.data.length);
    const fresh = datasets();
    fresh.forEach((dataset, i) => {
      const existing = current.data.datasets[i];
      if (existing) Object.assign(existing, { data: dataset.data, spanGaps: dataset.spanGaps });
      else current.data.datasets.push(dataset);
    });
    current.data.datasets.length = fresh.length;
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    current.update(first || reduce ? "none" : undefined);
  }, [t, series]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="chart-frame" style={{ position: "relative", height }}>
      <canvas ref={canvas} role="img" aria-label={series.map((s) => s.label).join(", ")} />
      {t.length < 2 && <div className="chart-empty">{words.collecting}</div>}
    </div>
  );
}
