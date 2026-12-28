// "Connect a repository": one dialog for every place that needs one (Code access, New project, New instance, and
// wherever the panel says that it cannot read a repository). One question, two ways:
//   GitHub      the person confirms on GitHub and comes back; code and pushes both work, nothing to copy
//   deploy key  two steps (the key, then the pushes), each with copy buttons and the page of GitHub to open
// The server knows where each repository is (/repository-setup, repos/connecting.py), so a closed page is resumed, and
// this page notices by itself when a step is done (lib/waiting.ts).

import { ArrowUpRight, Check, CircleCheck, Copy, KeyRound, Plug, RefreshCw } from "lucide-react";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, errorText } from "@/api/client";
import type { RepositorySetup, RepositorySetupMeta } from "@/api/types";
import { useCan } from "@/components/Session";
import { Button, Callout, CopyField, Field, Spinner, Tag } from "@/components/app/basics";
import { StepIn } from "@/components/app/effects";
import { Modal, useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { useT } from "@/i18n";
import words from "@/i18n/connect-repository";
import pushWords from "@/i18n/instant-updates";
import { looksLikeRepository, postToGitHub, rememberAway } from "@/lib/connect-repository";
import { useDebounced } from "@/lib/debounced";
import { pathParts } from "@/lib/path-part";
import { webAddress } from "@/lib/safe-path";
import { useWaiting } from "@/lib/waiting";

type Way = "github" | "key";
type Answer = Awaited<ReturnType<typeof send>>;
const JUST_PUSH = "Just the push event"; // GitHub's own words
const TAB = "sudoo-github"; // the tab GitHub opens in when the page behind this dialog must stay
const pathOf = (repo: string) => `/repository-setup/${pathParts(repo)}`;
const send = (path: string, body?: unknown) => api.postPage<RepositorySetup>(path, body);

/** GitHub's own field, button and value names: left to right, as on GitHub's pages. */
const Name = ({ children }: { children: string }) => <b dir="ltr">{children}</b>;

export interface ConnectRepositoryProps {
  /** which repository (any address of it); without one the dialog asks */
  repository?: string;
  /** show the two ways although it is connected */
  change?: boolean;
  /** make a new secret for the repository's instant pushes */
  renew?: boolean;
  /** GitHub sent a request to the organisation's owner instead of installing */
  asked?: boolean;
  /** a form behind this dialog must stay: GitHub opens in another tab */
  keepPage?: boolean;
  onReady?: (repository: string) => void;
  /** the code can be read (its pushes may still not arrive at once) */
  onReadable?: (repository: string) => void;
  onClose: () => void;
}

export function ConnectRepository(props: ConnectRepositoryProps) {
  const { repository, renew, asked, keepPage, onReady, onReadable, onClose } = props;
  const t = useT(words);
  const toast = useToast();
  const client = useQueryClient();
  const [address, setAddress] = useState(repository ?? "");
  const [setup, setSetup] = useState<RepositorySetup | null>(null);
  const [meta, setMeta] = useState<RepositorySetupMeta>({ check_seconds: 5, check_minutes: 15 });
  const [choosing, setChoosing] = useState(!!props.change); // the ways are shown whatever the step
  const [chosen, setChosen] = useState<Way | null>(null);
  const [looking, setLooking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [problem, setProblem] = useState("");
  const [blocked, setBlocked] = useState<GitHubPage | null>(null); // the browser opened no tab: a link takes its place
  const [secret, setSecret] = useState("");
  const [before, setBefore] = useState<Way | null>(null); // how it was connected when the dialog opened
  const looked = useRef(""); // the address `setup` is about
  const ready = useRef(onReady);
  ready.current = onReady;
  const readable = useRef(onReadable);
  readable.current = onReadable;

  const take = useCallback(
    (answer: Answer) => {
      const found = answer.data;
      setSetup(found);
      if (answer.meta) setMeta(answer.meta as unknown as RepositorySetupMeta);
      if (found.messages.secret) setSecret(found.messages.secret);
      for (const key of ["push-messages", "deploy-keys", "github-app", "github-repositories"])
        void client.invalidateQueries({ queryKey: [key] });
      return found;
    },
    [client],
  );

  const look = useCallback(
    async (text: string) => {
      looked.current = text;
      setLooking(true);
      setProblem("");
      try {
        const answer = await send("/repository-setup", { repo: text });
        if (looked.current !== text) return null; // another address was typed meanwhile
        // how it is connected now, not a way that was begun
        setBefore(["done", "messages"].includes(answer.data.step) ? answer.data.way : null);
        return take(answer);
      } catch (error) {
        if (looked.current === text) setProblem(errorText(error));
        return null;
      } finally {
        if (looked.current === text) setLooking(false);
      }
    },
    [take],
  );

  // the server is asked as soon as an address is there
  useEffect(() => {
    const text = address.trim();
    if (text === looked.current) return;
    looked.current = "";
    setSetup(null);
    setProblem("");
    setLooking(false);
    if (!looksLikeRepository(text)) return;
    const timer = window.setTimeout(() => void look(text), repository ? 0 : 500);
    return () => window.clearTimeout(timer);
  }, [address, look, repository]);

  const step = choosing || !setup ? "choose" : renew && !(secret && secretWorks(setup)) ? "messages" : setup.step;
  const github = setup?.github ?? null;
  const offered =
    chosen ?? (choosing && setup?.way === "github" ? "key" : github && !github.possible ? "key" : "github");
  const name = setup?.name ?? repository ?? "";

  const waiting = useWaiting(
    !!setup && (step === "github" || step === "key" || (step === "messages" && !!setup.messages.set_up)),
    async () => {
      if (!setup) return;
      take(await api.page<RepositorySetup>(`${pathOf(setup.name)}${step === "messages" ? "" : "?check=true"}`));
    },
    meta.check_seconds,
    meta.check_minutes,
  );

  const done = step === "done";
  useEffect(() => {
    if (done && setup) ready.current?.(setup.name);
    if ((done || step === "messages") && setup) readable.current?.(setup.name);
  }, [done, step, setup?.name]);

  // a new step is read out and has the focus
  const heading = useRef<HTMLHeadingElement>(null);
  const shown = useRef(step);
  useEffect(() => {
    if (shown.current === step) return;
    shown.current = step;
    heading.current?.focus();
  }, [step]);

  const attempt = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setProblem("");
    try {
      await work();
    } catch (error) {
      setProblem(errorText(error));
    } finally {
      setBusy(false);
    }
  };

  /** Opens GitHub for what is missing: in this tab, or in another one when the page behind must stay. */
  const goToGitHub = (found: RepositorySetup, tab: Window | null) => {
    const needs = found.github;
    if (!needs || needs.action === "ready") {
      tab?.close();
      return Promise.resolve();
    }
    rememberAway({ repo: found.name, tab: !!keepPage });
    if (needs.action !== "create") {
      if (tab) tab.location.href = webAddress(needs.url);
      else if (!keepPage) window.location.assign(webAddress(needs.url));
      else setBlocked({ step: "github", url: needs.url });
      return Promise.resolve();
    }
    return (
      api
        // on the person's own account, for everybody: whoever manages a repository can then add it
        .post<{ action: string; manifest: unknown }>("/github/app/manifest", { public: true })
        .then((made) => {
          if (tab || !keepPage) postToGitHub(made.action, made.manifest, tab ? TAB : undefined);
          else setBlocked({ step: "github", url: made.action, manifest: made.manifest });
        })
    );
  };
  const openTab = () => {
    setBlocked(null);
    if (!keepPage) return null;
    const tab = window.open("about:blank", TAB); // now, while the click counts: later it would be blocked
    if (tab) tab.opener = null;
    return tab;
  };

  const go = (way: Way) => {
    const tab = way === "github" && github?.action !== "ready" ? openTab() : null;
    void attempt(async () => {
      try {
        const found = take(await send(`${pathOf(setup!.name)}/way`, { way }));
        setChoosing(false);
        if (way === "github") await goToGitHub(found, tab);
      } catch (error) {
        tab?.close();
        throw error;
      }
    });
  };

  // the second step makes its address and secret by itself; a secret that was shown before cannot be shown again
  const made = useRef(false);
  const makeSecret = (again: boolean) =>
    attempt(async () => {
      if (!setup!.started && setup!.way !== "github") await send(`${pathOf(setup!.name)}/way`, { way: "key" });
      take(await send(`${pathOf(setup!.name)}/messages`, again ? { new_secret: true } : {}));
    });
  useEffect(() => {
    if (step !== "messages" || made.current || secret || !setup) return;
    if (setup.messages.set_up && !renew) return;
    made.current = true;
    void makeSecret(setup.messages.set_up);
  }, [step, setup, secret, renew]);

  const copy = async (text: string, title: string, detail?: string) => {
    try {
      await navigator.clipboard.writeText(text);
      toast("success", title, detail);
    } catch {
      // not allowed here: the value is on the page, with its own copy button
    }
  };
  const copyAndOpen = async (text: string, title: string, url: string) => {
    await copy(text, title);
    const tab = window.open(webAddress(url), "_blank");
    if (tab) tab.opener = null;
    setBlocked(tab ? null : { step, url });
  };

  const wayBack = (step === "github" || step === "key") && (
    <Button
      variant="ghost"
      onClick={() => {
        setChoosing(true);
        if (!setup?.github) void look(name);
      }}
    >
      {t.back}
    </Button>
  );
  const footer =
    step === "choose" ? (
      <>
        <Button onClick={onClose}>{t.cancel}</Button>
        <Button
          variant="primary"
          icon={offered === "github" ? <Plug /> : <KeyRound />}
          loading={busy || (looking && !setup)}
          disabled={!setup || (offered === "github" && !github?.possible)}
          onClick={() => go(offered)}
        >
          {offered === "github" ? t.github.title : t.continue}
        </Button>
      </>
    ) : done ? (
      <Button variant="primary" icon={<Check />} onClick={onClose}>
        {t.done}
      </Button>
    ) : (
      <>
        {wayBack}
        <Button onClick={onClose}>{step === "messages" ? t.later : t.close}</Button>
      </>
    );

  return (
    <Modal title={name && step !== "choose" ? t.title(name) : t.connect} onClose={onClose} footer={footer}>
      <StepIn className="stack connect-repository" step={step} order={ORDER[step]}>
        {step === "choose" && (
          <>
            {repository ? (
              <p className="mono" dir="ltr">
                {name}
              </p>
            ) : (
              <Field label={t.address} hint={t.addressHint}>
                <Input
                  dir="ltr"
                  autoFocus
                  autoComplete="off"
                  spellCheck={false}
                  value={address}
                  onChange={(event) => setAddress(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter" && setup && !busy) go(offered);
                  }}
                />
              </Field>
            )}
            <div aria-live="polite">
              {looking ? <p className="small muted">{t.looking}</p> : <Found setup={setup} />}
            </div>
            {(setup || !repository) && (
              <Ways setup={setup} offered={offered} current={choosing ? before : null} onChoose={setChosen} />
            )}
            {choosing && before && <p className="small muted">{t.keepsWorking}</p>}
          </>
        )}
        {step === "github" && setup && (
          <>
            <Heading ref={heading}>{t.onGitHub.title}</Heading>
            {asked ? <Callout>{t.onGitHub.asked}</Callout> : <p>{githubStep(t.onGitHub, setup)}</p>}
            <div>
              <Button
                variant="primary"
                icon={<ArrowUpRight className="flip-rtl" />}
                loading={busy}
                disabled={!github?.possible}
                onClick={() => {
                  const tab = openTab();
                  void attempt(() => goToGitHub(setup, tab));
                }}
              >
                {t.onGitHub.open}
              </Button>
            </div>
            {setup.reading?.reason === "app_waiting" && !asked && github?.action === "choose" && (
              <p className="small muted">{t.onGitHub.still(setup.name)}</p>
            )}
            <Refusal reason={setup.reading?.reason} />
            <Waiting waiting={waiting} manual={!meta.check_seconds} />
            {(github?.action === "install" || github?.action === "create") && (
              <details className="small">
                <summary>{t.code.help}</summary>
                <Helps helps={t.onGitHub.helps} />
              </details>
            )}
            {github?.url && (
              <Colleague
                text={[
                  t.colleague.githubTitle(setup.name),
                  t.colleague.open(github.url),
                  githubStep(t.onGitHub, setup),
                ]}
                copy={copy}
              />
            )}
          </>
        )}
        {step === "key" && setup?.key && (
          <>
            <Heading ref={heading} over={t.step("1")}>
              {t.code.title}
            </Heading>
            <p>{t.code.text}</p>
            <div>
              <Button
                variant="primary"
                icon={<Copy />}
                onClick={() => void copyAndOpen(setup.key!.public_key, t.code.copied, setup.key!.page_url)}
              >
                {t.code.open}
              </Button>
            </div>
            <Fields
              title={t.code.fill}
              rows={[
                { name: "Title", value: "Sudoo.sh" },
                { name: "Key", value: setup.key.public_key, hidden: true },
                { name: "Allow write access", off: t.code.leave },
              ]}
              press="Add key"
            />
            {setup.reading?.reason === "key_elsewhere" && <Callout tone="warning">{t.code.elsewhere}</Callout>}
            <Refusal reason={setup.reading?.reason} />
            <Waiting waiting={waiting} manual={!meta.check_seconds} />
            <details className="small">
              <summary>{t.code.help}</summary>
              <Helps helps={t.code.helps} />
              <Button
                size="sm"
                icon={<RefreshCw />}
                loading={busy}
                onClick={() => void attempt(async () => take(await send(`${pathOf(setup.name)}/key`)))}
              >
                {t.code.another}
              </Button>
            </details>
            <Colleague
              text={[
                t.colleague.keyTitle(setup.name),
                t.colleague.open(setup.key.page_url),
                t.colleague.field("Title", "Sudoo.sh"),
                t.colleague.field("Key", setup.key.public_key),
                t.colleague.off("Allow write access"),
                t.colleague.press("Add key"),
              ]}
              copy={copy}
            />
          </>
        )}
        {step === "messages" && setup && (
          <>
            <Heading ref={heading} over={renew || !setup.started ? undefined : t.step("2")}>
              {t.pushes.title}
            </Heading>
            {!setup.messages.address_public && <Callout tone="warning">{t.pushes.private}</Callout>}
            {!setup.messages.set_up ? (
              !problem && <Spinner />
            ) : !secret ? (
              <>
                <Callout>{t.pushes.lost}</Callout>
                <div>
                  <Button variant="primary" icon={<KeyRound />} loading={busy} onClick={() => void makeSecret(true)}>
                    {t.pushes.newSecret}
                  </Button>
                </div>
              </>
            ) : (
              <>
                <p>{renew ? t.pushes.editText : t.pushes.text}</p>
                <div>
                  <Button
                    variant="primary"
                    icon={<Copy />}
                    onClick={() =>
                      void copyAndOpen(
                        setup.messages.address ?? "",
                        t.pushes.copied,
                        renew ? setup.messages.page_url : setup.messages.new_page_url,
                      )
                    }
                  >
                    {t.pushes.open}
                  </Button>
                </div>
                <Fields
                  title={t.code.fill}
                  rows={[
                    { name: "Payload URL", value: setup.messages.address ?? "" },
                    { name: "Content type", plain: "application/json" },
                    { name: "Secret", value: secret, hidden: true },
                    { name: "Which events", plain: JUST_PUSH },
                  ]}
                  press={renew ? "Update webhook" : "Add webhook"}
                />
                <Colleague
                  text={[
                    t.colleague.pushTitle(setup.name),
                    t.colleague.open(renew ? setup.messages.page_url : setup.messages.new_page_url),
                    t.colleague.field("Payload URL", setup.messages.address ?? ""),
                    t.colleague.field("Content type", "application/json"),
                    t.colleague.secret,
                    t.colleague.field("Which events", JUST_PUSH),
                    t.colleague.press(renew ? "Update webhook" : "Add webhook"),
                  ]}
                  detail={t.colleague.copiedSecret}
                  copy={copy}
                />
              </>
            )}
            <PushRefusal setup={setup} />
            {setup.messages.set_up && <Waiting waiting={waiting} manual={!meta.check_seconds} />}
          </>
        )}
        {done && setup && (
          <div className="stack" role="status">
            <Heading ref={heading}>
              <Check color="var(--positive)" aria-hidden="true" /> {t.ready.title}
            </Heading>
            <p>{setup.instant ? t.ready.text : t.ready.slow(String(setup.messages.check_minutes))}</p>
            {before === "key" && setup.way === "github" && <p className="small muted">{t.ready.tidy}</p>}
          </div>
        )}
        {blocked?.step === step && <Blocked page={blocked} />}
        {problem && <Callout tone="danger">{problem}</Callout>}
      </StepIn>
    </Modal>
  );
}

/** Which step is further on; GitHub and the key are two ways to do the same one. */
const ORDER = { choose: 0, github: 1, key: 1, messages: 2, done: 3 } as const;

/** Whether the secret made here is proven: GitHub's message to the repository's own address was accepted. */
const secretWorks = ({ messages }: RepositorySetup) =>
  !messages.secret && (messages.state === "ready" || (messages.state === "working" && messages.via === "repository"));

function githubStep(t: (typeof words)["en"]["onGitHub"], setup: RepositorySetup): string {
  const action = setup.github?.action;
  if (action === "create") return t.create;
  if (action === "resume") return t.resume;
  return action === "choose" ? t.choose(setup.name) : t.install(setup.name);
}

function Heading({ over, children, ref }: { over?: string; children: ReactNode; ref: React.Ref<HTMLHeadingElement> }) {
  return (
    <div>
      {over && <p className="small muted">{over}</p>}
      <h3 ref={ref} tabIndex={-1} className="row">
        {children}
      </h3>
    </div>
  );
}

/** What GitHub may show instead of what the steps say, and what to do then. */
function Helps({ helps }: { helps: [string, string][] }) {
  return (
    <dl>
      {helps.map(([what, next]) => (
        <div key={what}>
          <dt>{what}</dt>
          <dd>{next}</dd>
        </div>
      ))}
    </dl>
  );
}

/** A page of GitHub for one step; one that starts a new app is sent the app's description. */
type GitHubPage = { step: string; url: string; manifest?: unknown };

/** The browser blocked the new tab: a link the person presses is never blocked. */
function Blocked({ page }: { page: GitHubPage }) {
  const t = useT(words).blocked;
  const label = (
    <>
      {t.open} <ArrowUpRight className="flip-rtl" />
    </>
  );
  return (
    <Callout tone="warning">
      <div className="stack-xs" role="alert">
        <span>{t.text}</span>
        {page.manifest === undefined ? (
          <a className="row" href={page.url} target="_blank" rel="noreferrer">
            {label}
          </a>
        ) : (
          <form method="post" action={page.url} target="_blank">
            <input type="hidden" name="manifest" value={JSON.stringify(page.manifest)} />
            <Button type="submit" size="sm">
              {label}
            </Button>
          </form>
        )}
      </div>
    </Callout>
  );
}

/** What looking at the address told, before a way is chosen. */
function Found({ setup }: { setup: RepositorySetup | null }) {
  const t = useT(words);
  if (!setup || setup.step !== "choose") return null;
  if (setup.reading?.ok) return <p className="small muted">{t.status.publicNow}</p>;
  if (setup.reading?.reason === "sso" || setup.reading?.reason === "unreachable")
    return <Refusal reason={setup.reading.reason} />;
  return <p className="small muted">{t.status.private}</p>;
}

function Refusal({ reason }: { reason?: string | null }) {
  const t = useT(words).status;
  if (reason !== "sso" && reason !== "unreachable") return null;
  return <Callout tone="warning">{t[reason]}</Callout>;
}

function PushRefusal({ setup }: { setup: RepositorySetup }) {
  const t = useT(words).pushes;
  const reasons = useT(pushWords).reasons;
  const refused = setup.messages.last_refused;
  if (!refused) return null;
  return <Callout tone="warning">{t.refused(reasons[refused.reason] ?? refused.reason)}</Callout>;
}

/** The two ways. What GitHub cannot do for this repository is said in its place, and the key is chosen instead. */
function Ways({
  setup,
  offered,
  current,
  onChoose,
}: {
  setup: RepositorySetup | null;
  offered: Way;
  current: Way | null;
  onChoose: (way: Way) => void;
}) {
  const t = useT(words);
  const github = setup?.github;
  const owner = github?.app_owner ?? "";
  const why =
    github?.action === "ask"
      ? t.github.ask
      : github?.action === "elsewhere"
        ? t.github.elsewhere(owner)
        : github?.action === "missing"
          ? t.github.missing(setup!.name.split("/")[0]!)
          : github?.action === "unknown"
            ? t.github.unknown
            : "";
  const text = why || (github?.action === "create" ? `${t.github.text} ${t.github.first}` : t.github.text);
  const mark = (way: Way) => (current === way ? t.current : way === "github" && !why ? t.recommended : undefined);
  return (
    <Choices
      label={t.how}
      value={offered}
      onChange={onChoose}
      options={[
        { id: "github", title: t.github.title, text, mark: mark("github"), off: !!why },
        { id: "key", title: t.key.title, text: t.key.text, mark: mark("key") },
      ]}
    />
  );
}

/** A question with a few answers, as real radio buttons: arrow keys, and one stop with Tab. */
function Choices<T extends string>({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: T | null;
  onChange: (value: T) => void;
  options: { id: T; title: string; text?: string; mark?: string; off?: boolean }[];
}) {
  const id = useId();
  return (
    <fieldset className="connect-ways">
      <legend>{label}</legend>
      {options.map((option) => (
        <label key={option.id} data-off={option.off || undefined}>
          <input
            type="radio"
            name={id}
            aria-labelledby={`${id}-${option.id}`}
            aria-describedby={option.text ? `${id}-${option.id}-text` : undefined}
            checked={value === option.id}
            disabled={option.off}
            onChange={() => onChange(option.id)}
          />
          <span className="stack-xs">
            <span className="row-wrap">
              <b id={`${id}-${option.id}`}>{option.title}</b>
              {option.mark && <Tag>{option.mark}</Tag>}
            </span>
            {option.text && (
              <span className="small muted" id={`${id}-${option.id}-text`}>
                {option.text}
              </span>
            )}
          </span>
        </label>
      ))}
    </fieldset>
  );
}

type FieldRow = { name: string; value?: string; hidden?: boolean; plain?: string; off?: string };

/** A small picture of GitHub's form: its own field names in their order, what goes into each, and its button. */
function Fields({ title, rows, press }: { title: string; rows: FieldRow[]; press: string }) {
  const t = useT(words);
  return (
    <div className="stack-sm">
      <p className="small">{title}</p>
      <dl className="connect-fields">
        {rows.map((row) => (
          <div key={row.name}>
            <dt dir="ltr">{row.name}</dt>
            <dd>
              {row.value !== undefined ? (
                <span role="group" aria-label={t.copy(row.name)}>
                  <CopyField value={row.value} block secret={row.hidden} />
                </span>
              ) : row.off ? (
                <span className="row">
                  <span className="connect-box" aria-hidden="true" /> {row.off}
                </span>
              ) : (
                <Name>{row.plain!}</Name>
              )}
            </dd>
          </div>
        ))}
      </dl>
      <p className="small">
        {t.code.press} <Name>{press}</Name>
      </p>
    </div>
  );
}

function Waiting({ waiting, manual }: { waiting: ReturnType<typeof useWaiting>; manual: boolean }) {
  const t = useT(words).waiting;
  return (
    <div className="row-wrap connect-waiting">
      <span className="small muted spacer" role="status">
        {manual ? t.manual : waiting.stopped ? `${t.stopped} ${t.manual}` : t.now}
      </span>
      <Button size="sm" icon={<RefreshCw />} loading={waiting.checking} onClick={waiting.checkNow}>
        {t.check}
      </Button>
    </div>
  );
}

function Colleague({
  text,
  detail,
  copy,
}: {
  text: string[];
  detail?: string;
  copy: (text: string, title: string, detail?: string) => Promise<void>;
}) {
  const t = useT(words).colleague;
  const [title, ...steps] = text;
  const all = [title, ...steps.map((line, n) => `${n + 1}. ${line}`)].join("\n");
  return (
    <div>
      <Button
        size="sm"
        variant="ghost"
        icon={<Copy />}
        onClick={() => void copy(all, t.copied, detail ?? t.copiedText)}
      >
        {t.button}
      </Button>
    </div>
  );
}

/** The button that opens the dialog for one repository, beside a message that the panel cannot read it. Nothing for
 *  people who may not manage repository access. */
export function ConnectRepositoryButton({ repository, onReady }: { repository: string; onReady?: () => void }) {
  const t = useT(words);
  const can = useCan();
  const [open, setOpen] = useState(false);
  // told when the dialog closes: the page behind then hides this button, and would take "Everything is ready" with it
  const connected = useRef(false);
  if (!can("github.manage") || !looksLikeRepository(repository)) return null;
  return (
    <>
      <Button size="sm" variant="primary" icon={<Plug />} onClick={() => setOpen(true)}>
        {t.connectThis}
      </Button>
      {open && (
        <ConnectRepository
          repository={repository}
          keepPage
          onReady={() => (connected.current = true)}
          onClose={() => {
            setOpen(false);
            if (connected.current) onReady?.();
            connected.current = false;
          }}
        />
      )}
    </>
  );
}

/** Under a field where a repository's address is typed: whether the panel can read it, and the way to connect it. */
export function RepositoryStatus({ address, onReady }: { address: string; onReady?: () => void }) {
  const t = useT(words);
  const can = useCan();
  const text = useDebounced(address.trim(), 500);
  const query = useQuery({
    queryKey: ["repository-setup", text],
    queryFn: () => send("/repository-setup", { repo: text }),
    enabled: can("github.manage") && looksLikeRepository(text),
    staleTime: 30_000,
    retry: false,
  });
  const found = query.data?.data;
  if (query.isFetching && !found) return <p className="small muted">{t.looking}</p>;
  if (!found) return null;
  return (
    <div className="row-wrap" role="status">
      {found.reading?.ok ? (
        <span className="small row">
          <CircleCheck size={16} color="var(--positive)" aria-hidden="true" /> {t.status.readable}
        </span>
      ) : (
        <>
          <span className="small">{t.status.private}</span>
          <ConnectRepositoryButton
            repository={found.name}
            onReady={() => {
              void query.refetch();
              onReady?.();
            }}
          />
        </>
      )}
    </div>
  );
}
