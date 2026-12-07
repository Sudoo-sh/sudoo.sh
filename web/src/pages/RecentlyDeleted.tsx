// Recently deleted (/recently-deleted): the panel's trash. Instances stopped at the end of their lifetime and waiting
// for deletion (each with Extend, which brings it back), then the instances deleted lately (DELETED_HISTORY_DAYS).
// Both are kept off the Overview, the project lists and a project's branches (api/queries.ts useLiveInstances).

import { ArrowLeft, CalendarX } from "lucide-react";
import { Link } from "react-router";
import { isTrashed, useDeletedInstances, useInstances } from "@/api/queries";
import { Button, Empty, LoadFailed, Skeleton } from "@/components/app/basics";
import { DeletedList } from "@/components/DeletedInstances";
import { ExpiryRow, useExtendChoices } from "@/components/ExpiringSoon";
import { Page, PageHead, useSubCrumb } from "@/components/Shell";
import { useT } from "@/i18n";
import words from "@/i18n/project-cards";

export function RecentlyDeletedPage() {
  const t = useT(words).trash;
  useSubCrumb(t.title);
  const { data: instances, isPending, error, refetch } = useInstances();
  const deleted = useDeletedInstances();
  const choices = useExtendChoices();
  const stopped = (instances ?? [])
    .filter(isTrashed)
    .sort((a, b) => (a.deletes_at ?? "").localeCompare(b.deletes_at ?? ""));
  return (
    <Page>
      <PageHead
        title={t.title}
        actions={
          <Button asChild variant="ghost">
            <Link to="/projects" viewTransition>
              <ArrowLeft className="flip-rtl" aria-hidden /> {t.back}
            </Link>
          </Button>
        }
      >
        {t.text}
      </PageHead>
      <section className="card expiry-card" aria-labelledby="stopped-title">
        <div className="expiry-head">
          <CalendarX aria-hidden />
          <div>
            <h2 id="stopped-title">{t.stoppedTitle}</h2>
            <p className="sub">{t.stoppedText}</p>
          </div>
        </div>
        {error && !instances ? (
          <LoadFailed error={error} onRetry={refetch} />
        ) : isPending ? (
          <div className="card-body">
            <Skeleton height={48} />
          </div>
        ) : stopped.length ? (
          <ul className="expiry-list">
            {stopped.map((instance) => (
              <ExpiryRow
                key={instance.name}
                instance={instance}
                at={new Date(instance.expires_at ?? instance.expired_at ?? 0).getTime()}
                choices={choices}
              />
            ))}
          </ul>
        ) : (
          <Empty icon={<CalendarX />} title={t.noneStopped} />
        )}
      </section>
      <DeletedList
        items={deleted.data}
        query=""
        loading={deleted.isPending}
        error={deleted.data ? null : deleted.error}
        onRetry={deleted.refetch}
      />
    </Page>
  );
}
