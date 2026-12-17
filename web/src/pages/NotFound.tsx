import { Compass, Lock } from "lucide-react";
import { Link } from "react-router";
import { Page, usePageTitleParts } from "@/components/Shell";
import { Button, Empty } from "@/components/app/basics";
import { useT } from "@/i18n";
import common from "@/i18n/common";

export function NotFoundPage() {
  const all = useT(common);
  const t = all.notFound;
  usePageTitleParts([all.pages.notFound], true);
  return (
    <Page>
      <div className="card">
        <Empty
          icon={<Compass />}
          title={t.title}
          level={1}
          action={
            <Button asChild variant="primary">
              <Link to="/" viewTransition>
                {t.home}
              </Link>
            </Button>
          }
        >
          {t.text}
        </Empty>
      </div>
    </Page>
  );
}

/** In place of a page the signed-in role may not open (a shared link, a bookmark): says so where the person landed,
 *  instead of moving them to the Overview without a word. */
export function NotAllowedPage() {
  const t = useT(common).notAllowed;
  return (
    <Page>
      <div className="card">
        <Empty
          icon={<Lock />}
          title={t.title}
          action={
            <Button asChild variant="primary">
              <Link to="/" viewTransition>
                {t.home}
              </Link>
            </Button>
          }
        >
          {t.text}
        </Empty>
      </div>
    </Page>
  );
}
