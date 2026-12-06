// "@sudoo/host": what a premium page imports from the panel in one place. Everything here is the panel's own code
// (the same objects the panel uses); premium builds may also import a listed panel module by its "@/<path>" name
// (shared.ts).

import { createElement } from "react";
import { Loading } from "@/components/app/basics";
import { useLocale } from "@/i18n";
import { premiumStrings } from "./loader";

export { api, ApiError, errorText } from "@/api/client";
export { keys, useCall } from "@/api/queries";
export { useCan, useMe } from "@/components/Session";
export { Page, PageHead, useSubCrumb } from "@/components/Shell";
export {
  AnimatedNumber,
  Button,
  Callout,
  CopyField,
  Empty,
  Field,
  Loading,
  Progress,
  Segmented,
  Spinner,
  Status,
  Switch,
  Tag,
} from "@/components/app/basics";
export { Drawer, Menu, MenuItem, MenuLabel, MenuSeparator, Modal, useToast } from "@/components/app/overlay";
// the design system's controls (shadcn), as the panel's own pages use them (since HOST_VERSION 2)
export { SelectBox } from "@/components/app/select";
export { Checkbox } from "@/components/ui/checkbox";
export { Input } from "@/components/ui/input";
export { Label } from "@/components/ui/label";
export { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group";
export { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table";
export { Textarea } from "@/components/ui/textarea";
export { JobDrawer } from "@/components/JobDrawer";
export { countIn, getLocale, iso, ltr, useLocale, useT, words } from "@/i18n";
export { ago, bytes, count, dateTime } from "@/lib/format";
export { premiumKey, usePremium } from "./loader";
export { PlanCard } from "./components";

/** Kept for premium packages built against HOST_VERSION 2: what was a grey placeholder bar is now the loading mark
 *  (Loading) in the same height; the width is no longer used. New code uses Loading. */
export function Skeleton({ height }: { height?: number; width?: number | string }) {
  return createElement(Loading, { height });
}

/** The version of this module's contract: it only grows (2: the design system's controls; 3: Loading). */
export const HOST_VERSION = 3;

/** A premium package's words from its strings.json, in the language shown (drawn again when it changes). */
export function usePremiumWords<T = Record<string, unknown>>(id: string): T {
  useLocale();
  return premiumStrings(id) as T;
}
