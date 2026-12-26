import { useEffect } from "react";
import { useKeepDataOffer } from "@/api/queries";
import { Callout, Switch } from "@/components/app/basics";
import { useT } from "@/i18n";
import words from "@/i18n/new-instance";

/** What starting from a backup does. That the data is neutralised is said only while that is so (`kept`). */
export function BackupText({ version, kept }: { version: string; kept: boolean }) {
  const t = useT(words);
  return (
    <p className="small muted">
      {t.backupText(version)}
      {!kept && ` ${t.backupNeutralised}`}
    </p>
  );
}

/** Under the backup chosen for a new instance: whether its data stays as it is, offered when the new instance brings back
 *  the deleted one the backup was taken from (RECREATE_KEEP_DATA), and otherwise what is missing for it. */
export function KeepData({
  file,
  request,
  value,
  onChange,
}: {
  file: string | null;
  request: Record<string, string>;
  value: boolean;
  onChange: (keep: boolean) => void;
}) {
  const t = useT(words);
  const { data: offer } = useKeepDataOffer(file, request);
  const offered = !!file && !!offer?.offered;
  // another backup, name, project or stage: chosen again, never carried over
  const asked = JSON.stringify([file, request]);
  useEffect(() => onChange(false), [asked]);
  if (!file || !offer) return null;
  if (!offered) {
    if (offer.code === "masked") return <p className="small muted">{t.keepDataNot.masked}</p>;
    if (offer.code === "name" || offer.code === "project" || offer.code === "stage")
      return <p className="small muted">{t.keepDataNot[offer.code](offer.instance)}</p>;
    return null;
  }
  return (
    <>
      <Switch checked={value} onChange={onChange} label={t.keepData} hint={t.keepDataHint(offer.instance)} />
      {value && (
        <Callout tone="warning">{request.stage === "production" ? t.keepDataOn : t.keepDataOnElsewhere}</Callout>
      )}
    </>
  );
}
