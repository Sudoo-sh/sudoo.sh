// Open Odoo and Connect as (the instance's header, a branch's history, a project's builds). "Open Odoo" signs in as the
// default Odoo user (OPEN_ODOO_DEFAULT_USER, or the project's or branch's own; src/sudoo/instances/open_odoo.py) with
// the same single-use link as Connect as, valid for a minute (POST /api/v1/instances/<name>/connect {"default": true},
// web/v1/connect.py). What it asks first is the server's: nothing more in development and staging, "Confirm it's you"
// in production (the shared dialog of api/client.ts opens on 403 "confirm_required"). When the default user is not
// there, the user picker opens instead. Its menu keeps "Connect as another user…" (a dialog to choose the user;
// production asks for "production" to be typed) and "Open without signing in". Every link is in the audit log.
// An instance asleep that a visit wakes (paused or stopped, not switched off, not on a locked branch) opens in a new tab
// at once, which wakes it and shows the "Starting up" page; once the panel says it runs, that same tab is sent on to
// the sign-in link, so it ends signed in rather than on Odoo's login page.

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, Check, ChevronDown, ExternalLink, KeyRound, LogIn, Search, UserRound } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { api, errorText } from "@/api/client";
import { openThroughPass } from "@/api/access-rules";
import { keys, useCall } from "@/api/queries";
import type { Instance } from "@/api/types";
import { useT } from "@/i18n";
import common from "@/i18n/common";
import toolWords from "@/i18n/tools";
import { afterRefusal } from "@/lib/open-odoo";
import { pathPart } from "@/lib/path-part";
import { Button, Callout, Field, Skeleton } from "./app/basics";
import { Menu, MenuItem, Modal, useToast } from "./app/overlay";
import { Input } from "./ui/input";
import { runsOdoo } from "@/lib/runs";
import { webAddress } from "@/lib/safe-path";

interface OdooUser {
  id: number;
  login: string;
  name: string;
}
interface ConnectLink {
  url: string;
  expires_at: string;
  login: string;
}

const ASLEEP = ["paused", "switched_off", "stopped"];
/** How long Open Odoo waits for an instance it woke to run, and how often it asks the panel meanwhile. */
export const WAKE_LIMIT_MS = 10 * 60_000;
export const WAKE_ASK_MS = 2_000;

const pause = (ms: number) => new Promise((resolve) => setTimeout(resolve, ms));

/** The one way to open an instance, everywhere: "Open Odoo", joined to a narrow menu. With `connectAs` (those who may
 *  connect: instances.connect) "Open Odoo" signs in as the default user, and the menu offers "Connect as another
 *  user…" and "Open without signing in"; a page may add a link to the instance's access details (`access`). Without
 *  it, "Open Odoo" opens the instance's address. An instance that is asleep opens by its address (the gateway starts
 *  it; signing in needs Odoo running); with `connectAs`, when a visit wakes it, the new tab is signed in once it runs.
 *  `size` "sm" in lists. */
export function ConnectButton({
  instance,
  connectAs = true,
  access,
  size,
}: {
  instance: Instance;
  connectAs?: boolean;
  access?: string | null;
  size?: "sm";
}) {
  const t = useT(toolWords).connect;
  const toast = useToast();
  const [open, setOpen] = useState(false);
  const [missing, setMissing] = useState<string | null>(null);
  const [ready, setReady] = useState<ConnectLink | null>(null);
  const signIn = useCall(
    () => api.post<ConnectLink>(`/instances/${pathPart(instance.name)}/connect`, { default: true }),
    [],
  );
  const client = useQueryClient();
  const [waking, setWaking] = useState(false);
  const mounted = useRef(true);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  const label = runsOdoo(instance) ? t.open : t.openPlain;
  if (!instance.url) return null;
  const asleep = ASLEEP.includes(instance.status);
  // a visit wakes it: the gateway refuses a switched-off instance, and a paused one on a locked branch
  const wakes = connectAs && asleep && instance.status !== "switched_off" && !instance.lock;
  const url = instance.url;
  // production: through the panel's pass, which its access rules (beta) accept from anywhere (api/access-rules.ts)
  const viaPass = (event: React.MouseEvent<HTMLAnchorElement>) => {
    if (instance.stage !== "production" || event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0)
      return;
    event.preventDefault();
    void openThroughPass(instance.name, url);
  };
  const plain = (
    <Button asChild variant="primary" size={size}>
      <a href={url} target="_blank" rel="noreferrer" onClick={viaPass}>
        {label} <ArrowUpRight className="flip-rtl" />
      </a>
    </Button>
  );
  // `woken`: the tab already opened on the instance (it woke it); it is sent on to the link instead of a new one
  const openDefault = (woken?: Window | null) =>
    signIn.mutate(undefined, {
      onSuccess: (link) => {
        if (woken && !woken.closed) {
          woken.location.href = webAddress(link.url);
          return;
        }
        const tab = window.open(webAddress(link.url), "_blank");
        if (tab) tab.opener = null;
        else setReady(link); // the browser held the new tab back: the person opens the link from a dialog
      },
      onError: (error) => {
        const next = afterRefusal(error);
        if (next.choose) {
          setMissing(next.login);
          setOpen(true);
        } else toast("error", t.notConnected, errorText(error));
      },
    });
  // the instance as the panel reads it (the same query as its page, so every view sees it wake), until it runs; false
  // when the tab was closed, it was switched off, the page went away or WAKE_LIMIT_MS passed
  const untilRunning = async (tab: Window | null) => {
    const ends = Date.now() + WAKE_LIMIT_MS;
    while (mounted.current && Date.now() < ends) {
      await pause(WAKE_ASK_MS);
      if (tab?.closed || !mounted.current) return false;
      try {
        const now = await client.fetchQuery({
          queryKey: keys.instance(instance.name),
          queryFn: () => api.get<Instance>(`/instances/${pathPart(instance.name)}`),
          staleTime: 0,
        });
        if (now.status === "online") return true;
        if (now.status === "switched_off") return false;
      } catch {
        // a missed answer (the panel restarting, the network): ask again
      }
    }
    return false;
  };
  const wake = (event: React.MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.button !== 0) return; // a plain tab, as asked
    let tab: Window | null;
    if (instance.stage === "production") {
      event.preventDefault();
      tab = openThroughPass(instance.name, url);
    } else {
      tab = window.open(webAddress(url), "_blank");
      // opened: the link itself does nothing more; held back: the link opens the address as before
      if (tab) {
        event.preventDefault();
        tab.opener = null;
      }
    }
    setWaking(true);
    void untilRunning(tab).then((running) => {
      if (!mounted.current) return;
      setWaking(false);
      if (running) openDefault(tab);
      else if (!tab?.closed) toast("error", t.wakeSlow, t.wakeSlowText);
    });
  };
  const signing = connectAs && !asleep;
  // waiting for it to run (its status moves on to "starting" meanwhile), then for the sign-in link
  const main =
    waking || (wakes && signIn.isPending) ? (
      <Button variant="primary" size={size} loading aria-live="polite">
        {waking ? t.waking : t.opening}
      </Button>
    ) : wakes ? (
      <Button asChild variant="primary" size={size}>
        <a href={url} target="_blank" rel="noreferrer" onClick={wake}>
          {label} <ArrowUpRight className="flip-rtl" />
        </a>
      </Button>
    ) : signing ? (
      <Button
        variant="primary"
        size={size}
        loading={signIn.isPending}
        aria-label={signIn.isPending ? t.opening : undefined}
        onClick={() => openDefault()}
      >
        {label} <ArrowUpRight className="flip-rtl" />
      </Button>
    ) : (
      plain
    );
  if (!connectAs && !access) return main;
  return (
    <>
      <span className="split-button">
        {main}
        <Menu
          trigger={(toggle) => (
            <Button
              variant="primary"
              size={size}
              icon={<ChevronDown />}
              onClick={toggle}
              aria-label={t.more}
              title={t.more}
            />
          )}
        >
          {(close) => (
            <>
              {connectAs && (
                <MenuItem
                  disabled={asleep}
                  onSelect={() => {
                    close();
                    setMissing(null);
                    setOpen(true);
                  }}
                >
                  <LogIn /> {t.connectAsOther}
                </MenuItem>
              )}
              {signing && (
                <MenuItem asChild>
                  <a
                    href={url}
                    target="_blank"
                    rel="noreferrer"
                    onClick={(event) => {
                      viaPass(event);
                      close();
                    }}
                  >
                    <ExternalLink /> {t.openWithout}
                  </a>
                </MenuItem>
              )}
              {access && (
                <MenuItem asChild>
                  <Link to={access} viewTransition onClick={close}>
                    <KeyRound /> {t.access}
                  </Link>
                </MenuItem>
              )}
            </>
          )}
        </Menu>
      </span>
      {open && (
        <ConnectDialog
          instance={instance}
          notice={missing != null ? t.defaultMissing(missing) : undefined}
          onClose={() => {
            setOpen(false);
            setMissing(null);
          }}
        />
      )}
      {ready && <LinkReady link={ready} onClose={() => setReady(null)} />}
    </>
  );
}

/** The link Open Odoo got, when the browser did not open the new tab itself: one press opens it (it works once, for
 *  a minute). */
function LinkReady({ link, onClose }: { link: ConnectLink; onClose: () => void }) {
  const t = useT(toolWords).connect;
  const c = useT(common).common;
  const left = useSecondsLeft(link.expires_at);
  return (
    <Modal
      title={t.linkReady}
      description={t.linkReadyText(link.login)}
      onClose={onClose}
      footer={
        <>
          <Button onClick={onClose}>{c.close}</Button>
          {left > 0 && (
            <Button asChild variant="primary" icon={<LogIn />}>
              <a href={link.url} target="_blank" rel="noreferrer" onClick={() => setTimeout(onClose, 300)}>
                {t.openAs(link.login)}
              </a>
            </Button>
          )}
        </>
      }
    >
      <Callout tone={left > 0 ? "success" : "warning"}>{left > 0 ? t.expires(left) : t.expired}</Callout>
    </Modal>
  );
}

function useSecondsLeft(until: string | null): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!until) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [until]);
  return until ? Math.max(0, Math.round((Date.parse(until) - now) / 1000)) : 0;
}

export function ConnectDialog({
  instance,
  notice,
  onClose,
}: {
  instance: Instance;
  /** why the dialog opened instead of Open Odoo signing in (its default user is missing) */
  notice?: string;
  onClose: () => void;
}) {
  const t = useT(toolWords).connect;
  const c = useT(common).common;
  const toast = useToast();
  const production = instance.stage === "production";
  const users = useQuery({
    queryKey: ["odoo-users", instance.name],
    queryFn: () => api.get<OdooUser[]>(`/instances/${pathPart(instance.name)}/odoo-users`),
    staleTime: 30_000,
  });
  const radios = useRef<HTMLDivElement>(null);
  const [find, setFind] = useState("");
  const [chosen, setChosen] = useState<OdooUser | null>(null);
  const [typed, setTyped] = useState("");
  const [link, setLink] = useState<ConnectLink | null>(null);
  const left = useSecondsLeft(link?.expires_at ?? null);
  const shown = useMemo(() => {
    const wanted = find.trim().toLowerCase();
    return (users.data ?? []).filter(
      (u) => !wanted || u.name.toLowerCase().includes(wanted) || u.login.toLowerCase().includes(wanted),
    );
  }, [users.data, find]);
  const focusable = shown.find((user) => user.id === chosen?.id) ?? shown[0];
  const selectUser = (user: OdooUser) => {
    setChosen(user);
    setLink(null);
  };
  const give = useCall(
    (user: OdooUser) =>
      api.post<ConnectLink>(`/instances/${pathPart(instance.name)}/connect`, {
        uid: user.id,
        ...(production ? { confirm_stage: "production" } : {}),
      }),
    [],
  );
  const ready = !!chosen && (!production || typed === "production");
  const getLink = () =>
    chosen &&
    give.mutate(chosen, {
      onSuccess: (answer) => setLink(answer),
      onError: (error) => toast("error", t.notConnected, errorText(error)),
    });

  const footer =
    link && left > 0 ? (
      <>
        <Button onClick={onClose}>{c.close}</Button>
        <Button asChild variant="primary" icon={<LogIn />}>
          <a href={link.url} target="_blank" rel="noreferrer" onClick={() => setTimeout(onClose, 300)}>
            {t.openAs(chosen?.name ?? link.login)}
          </a>
        </Button>
      </>
    ) : (
      <>
        <Button onClick={onClose}>{c.cancel}</Button>
        <Button
          variant="primary"
          icon={<LogIn />}
          disabled={!ready}
          loading={give.isPending}
          onClick={() => {
            setLink(null);
            getLink();
          }}
        >
          {t.getLink}
        </Button>
      </>
    );
  return (
    <Modal title={t.title} description={t.text} onClose={onClose} footer={footer}>
      <div className="stack">
        {notice && <Callout tone="info">{notice}</Callout>}
        {production && <Callout tone="warning">{t.productionWarning}</Callout>}
        {link ? (
          <Callout tone={left > 0 ? "success" : "warning"}>{left > 0 ? t.expires(left) : t.expired}</Callout>
        ) : null}
        <div className="input-group">
          <Search aria-hidden="true" />
          <Input
            type="search"
            value={find}
            placeholder={t.search}
            aria-label={t.search}
            onChange={(e) => setFind(e.target.value)}
          />
        </div>
        <div ref={radios} className="user-pick" role="radiogroup" aria-label={t.choose}>
          {users.isPending ? (
            <>
              <Skeleton height={44} />
              <Skeleton height={44} />
            </>
          ) : users.error ? (
            <Callout tone="danger">{errorText(users.error)}</Callout>
          ) : !shown.length ? (
            <p className="small muted">{users.data?.length ? t.noMatches : t.none}</p>
          ) : (
            shown.map((user, index) => (
              <button
                key={user.id}
                type="button"
                role="radio"
                aria-checked={chosen?.id === user.id}
                tabIndex={focusable?.id === user.id ? 0 : -1}
                onClick={() => selectUser(user)}
                onKeyDown={(event) => {
                  const rtl = event.currentTarget.closest('[dir="rtl"]') !== null;
                  const steps = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: rtl ? 1 : -1, ArrowRight: rtl ? -1 : 1 };
                  const step = steps[event.key as keyof typeof steps];
                  if (step === undefined) return;
                  event.preventDefault();
                  const next = (index + step + shown.length) % shown.length;
                  selectUser(shown[next]!);
                  radios.current?.querySelectorAll<HTMLButtonElement>('[role="radio"]')[next]?.focus();
                }}
              >
                <UserRound aria-hidden="true" />
                <span className="who">
                  <b>
                    <bdi>{user.name}</bdi>
                  </b>
                  <span className="xsmall faint mono" dir="ltr">
                    {user.login}
                  </span>
                </span>
                {chosen?.id === user.id && <Check aria-hidden className="connect-selected-mark" />}
              </button>
            ))
          )}
        </div>
        {chosen && (
          <p className="small connect-selected" role="status">
            <b>{t.selected}</b> <bdi>{chosen.name}</bdi>{" "}
            <bdi dir="ltr" className="mono">
              {chosen.login}
            </bdi>
          </p>
        )}
        {production && (
          <Field
            label={
              <>
                {t.typeProduction(
                  <code key="p" dir="ltr">
                    production
                  </code>,
                )}
              </>
            }
            htmlFor="connect-production"
          >
            <Input id="connect-production" dir="ltr" value={typed} onChange={(e) => setTyped(e.target.value)} />
          </Field>
        )}
        {!chosen && <p className="small muted">{t.chooseFirst}</p>}
        <p className="xsmall faint">{t.noPasswords}</p>
      </div>
    </Modal>
  );
}
