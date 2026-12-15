// A button that says what the job it started is doing (components/app/effects.tsx TextSwap and useDone): kept apart
// from the effects so that they do not need the buttons.

import type { ReactNode } from "react";
import { useEffectsOn } from "@/lib/effects";
import { Button, MarkSpinner } from "./basics";
import { TextSwap } from "./effects";
import { MorphIcon, SuccessCheck } from "./motion";

/** A button whose label and icon follow what it started: "Restart", then "Restarting…" with a spinner while its job
 *  runs, then "Restarted" with a check drawing in for a moment (`done`, from useDone). Effects off: the plain button,
 *  its label unchanged. */
export function StateButton({
  icon,
  labels,
  running,
  done,
  ...props
}: Omit<Parameters<typeof Button>[0], "children" | "icon"> & {
  icon: ReactNode;
  labels: { idle: string; busy: string; done: string };
  running: boolean;
  done: boolean;
}) {
  const animate = useEffectsOn();
  if (!animate)
    return (
      <Button icon={icon} {...props}>
        {labels.idle}
      </Button>
    );
  const state = running ? "busy" : done ? "done" : "idle";
  return (
    <Button
      icon={<MorphIcon icons={{ idle: icon, busy: <MarkSpinner />, done: <SuccessCheck /> }} active={state} />}
      data-state={state}
      {...props}
    >
      <TextSwap text={labels[state]} reserve={[labels.idle, labels.busy, labels.done]} />
    </Button>
  );
}
