import { safeNext, webAddress } from "@/lib/safe-path";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Eye, EyeOff, Fingerprint, KeyRound, LifeBuoy, Lock, Mail, Smartphone } from "lucide-react";
import { lazy, Suspense, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from "react-router";
import { api, ApiError, errorText, setCsrfToken } from "@/api/client";
import { isTooLong, startDeadline } from "@/lib/signin-deadline";
import { usePortal } from "@/api/clients";
import { keys, useSession, useSetup } from "@/api/queries";
import type { PasskeyCeremony, PortalInfo, SecondFactorChallenge, Session, SignInOptions } from "@/api/types";
import { usePasskeyFailure } from "@/components/Passkeys";
import { ForgotPassword } from "@/components/AdminContact";
import passkeyWords from "@/i18n/passkeys";
import { getPasskey, passkeysSupported } from "@/lib/webauthn";
import { Brand, Mark } from "@/components/app/Brand";
import { Button, Callout, Field, Spinner } from "@/components/app/basics";
import { GitHubMark } from "@/components/app/GitHubMark";
import { useToast } from "@/components/app/overlay";
import { Input } from "@/components/ui/input";
import { OtpInput, type CodeResult } from "@/components/app/OtpInput";
import { LanguageSwitch } from "@/components/LanguageSwitch";
import { ThemeButton } from "@/components/ThemeButton";
import { SuccessCheck } from "@/components/app/motion";
import { reducedMotion } from "@/lib/motion";
import { useT } from "@/i18n";
import auth from "@/i18n/auth";
import clientWords from "@/i18n/clients";
import { redirectTarget, signInLookFor } from "@/lib/frame";
import { TextReveal } from "@/components/app/effects";
import { useDocumentTitle } from "@/lib/page-title";
import { startSession } from "@/lib/session-cache";
import common from "@/i18n/common";

// the story beside the form: its own small file, loaded once the form is drawn (the form never waits for it); the
// empty column it takes is there from the start, so nothing moves when it arrives
const HowItWorks = lazy(() => import("@/components/HowItWorks"));

type Company = NonNullable<PortalInfo["company"]>;

/** The company's own name and logo when the panel has them (Selling settings: what its customers see on their
 *  e-mails), so a partner's clients see the partner; otherwise Sudoo.sh. */
function SignInBrand({ company }: { company: Company | null }) {
  if (!company?.name) return <Brand to="/login" />;
  return (
    <Link to="/login" className="brand" viewTransition>
      {company.logo_url ? (
        <img src={company.logo_url} alt="" className="brand-logo" />
      ) : (
        <span className="mark">
          <Mark />
        </span>
      )}
      <span className="truncate">{company.name}</span>
    </Link>
  );
}

/** The story of how a change goes live, beside the sign-in form (below it on a phone). */
export function Story({ company }: { company: Company | null }) {
  return (
    <Suspense fallback={<section className="auth-story" aria-hidden="true" />}>
      <HowItWorks company={company} />
    </Suspense>
  );
}

/** The brand to show: the company's own (Selling settings), else, at the client portal's address, its name. */
function companyOf(portal: PortalInfo | undefined): Company | null {
  if (portal?.company?.name) return portal.company;
  if (portal?.portal && portal.name) return { name: portal.name, logo_url: null };
  return null;
}

const FACTOR_ICON: Record<string, React.ReactNode> = {
  totp: <Smartphone size={16} />,
  email: <Mail size={16} />,
  passkey: <Fingerprint size={16} />,
};

const useSignInOptions = () =>
  useQuery({
    queryKey: ["sign-in-options"],
    queryFn: () => api.get<SignInOptions>("/session/options"),
    retry: false,
    staleTime: 60_000,
  });

type FirstStep = Session | { second_factor: SecondFactorChallenge } | { redirect: { address: string; url: string } };

/**
 * Signing in: Continue with GitHub (when the panel offers it), then the e-mail address with the password, or a code
 * sent to that address instead (no password). Each may lead to the second factor's code. The server decides which
 * ways an account may use; this page only offers what the panel has turned on.
 */
export function LoginPage() {
  const { data: session } = useSession();
  const { data: setup } = useSetup();
  const { data: options } = useSignInOptions();
  const client = useQueryClient();
  const navigate = useNavigate();
  const location = useLocation();
  const [params] = useSearchParams();
  const next = safeNext(params.get("next"));
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [challenge, setChallenge] = useState<SecondFactorChallenge | null>(
    (location.state as { challenge?: SecondFactorChallenge } | null)?.challenge ?? null,
  );
  const [choosingFactor, setChoosingFactor] = useState(true);
  const [otherWays, setOtherWays] = useState(false); // the fallbacks (recovery code) behind "Other ways to sign in"
  const [method, setMethod] = useState(challenge?.methods[0]?.name ?? "");
  const [inbox, setInbox] = useState<string | null>(null); // the address a sign-in code was sent to
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<"" | "password" | "code" | "github" | "verify" | "passkey">("");
  const [error, setError] = useState("");
  const [shake, setShake] = useState(false);
  const [codeResult, setCodeResult] = useState<CodeResult | null>(null);
  const [resendIn, setResendIn] = useState(challenge?.sent_to ? 60 : 0);
  const [notice, setNotice] = useState(""); // why the start step is shown again: the sign-in waited too long
  const t = useT(auth).login;
  useDocumentTitle([useT(common).pages.signIn]);
  const pk = useT(passkeyWords).signIn;
  const passkeyFailure = usePasskeyFailure();
  const p = useT(clientWords).portal;
  const { data: portalInfo } = usePortal();
  const look = signInLookFor(portalInfo);
  const company = companyOf(portalInfo);
  const [elsewhere, setElsewhere] = useState<string | null>(null);
  const [showPassword, setShowPassword] = useState(false);
  // which way the card moves to the next step: on to the code, or back to the start
  const [direction, setDirection] = useState<"forward" | "back">("forward");
  const [done, setDone] = useState(false); // signed in: the tick shows a moment before the panel opens

  useEffect(() => {
    if (resendIn <= 0) return;
    const timer = setTimeout(() => setResendIn(resendIn - 1), 1000);
    return () => clearTimeout(timer);
  }, [resendIn]);

  // the sign-in waited too long (the panel dropped it): back to the start, the e-mail kept, the password asked again
  const expire = () => {
    setDirection("back");
    setChallenge(null);
    setInbox(null);
    setCode("");
    setPassword("");
    setError("");
    setCodeResult(null);
    setNotice(t.tookTooLong);
  };
  // the second step has as long as the panel said; then the page returns to the start by itself
  const deadline = challenge?.expires_in;
  const waiting = Boolean(challenge) && !done;
  useEffect(() => {
    if (!waiting) return;
    return startDeadline(deadline, expire);
    // `expire` only sets state; the timer restarts when a new answer brings new seconds (a new e-mail code)
  }, [waiting, challenge]);

  if (setup?.needed) return <Navigate to="/setup" replace />;
  if (session && !done) return <Navigate to={next} replace />; // (while the tick draws, it waits for it)

  const signedIn = (me: Session) => {
    setCsrfToken(me.csrf_token);
    setDone(true);
    // the session is kept (and the page left) once the tick has drawn; at once with reduced motion
    setTimeout(
      () => {
        startSession(client, me);
        navigate(next, { replace: true, viewTransition: true });
      },
      reducedMotion() ? 0 : 900,
    );
  };
  const fail = (err: unknown) => {
    setError(passkeyFailure(err));
    setCodeResult("error");
    setShake(true);
    setTimeout(() => setShake(false), 350);
  };
  const firstStep = (answer: FirstStep) => {
    setCode("");
    if ("redirect" in answer) {
      // the account signs in at the other address (staff at the panel's, clients at the portal's): nothing started
      setElsewhere(answer.redirect.address === "panel" ? p.staffHere : p.clientHere);
      const target = redirectTarget(answer.redirect);
      if (target) setTimeout(() => window.location.assign(target), 1500);
    } else if ("second_factor" in answer) {
      setDirection("forward");
      setInbox(null);
      setChallenge(answer.second_factor);
      setChoosingFactor(true);
      setMethod(answer.second_factor.methods[0]!.name);
      setCodeResult(null);
      if (answer.second_factor.sent_to) setResendIn(60);
    } else signedIn(answer);
  };
  const run = async (what: typeof busy, call: () => Promise<void>) => {
    setBusy(what);
    setError("");
    setNotice("");
    try {
      await call();
    } catch (err) {
      fail(err);
    } finally {
      setBusy("");
    }
  };

  const submitPassword = (event: FormEvent) => {
    event.preventDefault();
    void run("password", async () => firstStep(await api.post<FirstStep>("/session", { username, password })));
  };
  const askCode = () => {
    if (!username.includes("@")) {
      fail(new Error(t.emailFirst));
      return;
    }
    void run("code", async () => {
      await api.post<{ sent_to: string }>("/session/email-code", { email: username.trim() });
      setDirection("forward");
      setInbox(username.trim());
      setCode("");
      setCodeResult(null);
      setResendIn(60);
    });
  };
  const github = () =>
    run("github", async () => {
      const { url } = await api.post<{ url: string }>("/session/github", {});
      window.location.assign(webAddress(url));
    });

  // a passkey on its own (no e-mail address), or as the second step: the browser's prompt, then the panel checks it
  const passkeySignIn = () =>
    run("passkey", async () => {
      const started = await api.post<PasskeyCeremony>("/session/passkey/options", {});
      const credential = await getPasskey(started.options);
      firstStep(await api.post<FirstStep>("/session/passkey", { ceremony: started.ceremony, credential }));
    });
  const passkeyStep = () =>
    run("passkey", async () => {
      try {
        const started = await api.post<PasskeyCeremony>("/session/second-factor/passkey/options", {});
        const credential = await getPasskey(started.options);
        signedIn(
          await api.post<Session>("/session/second-factor/passkey/verify", { ceremony: started.ceremony, credential }),
        );
      } catch (err) {
        if (err instanceof ApiError && isTooLong(err.status, err.detail)) return expire();
        throw err;
      }
    });
  const offerPasskey = Boolean(options?.passkey) && passkeysSupported();

  const recovering = method === "recovery";
  const changeCode = (value: string) => {
    setCode(value);
    if (codeResult) setCodeResult(null);
  };
  const codeReady = (value: string) => (recovering ? value.replace(/[\s-]/g, "").length === 10 : value.length === 6);
  const submitCode = (value = code) => {
    if (!codeReady(value)) return;
    void run("verify", async () => {
      try {
        if (inbox) {
          const answer = await api.post<FirstStep>("/session/email-code/verify", { email: inbox, code: value });
          setCodeResult("success");
          firstStep(answer);
        } else {
          const answer = await api.post<Session>("/session/second-factor", { method, code: value });
          setCodeResult("success");
          signedIn(answer);
        }
      } catch (err) {
        setCode("");
        if (err instanceof ApiError && isTooLong(err.status, err.detail)) return expire();
        throw err;
      }
    });
  };

  const sendEmail = async () => {
    setError("");
    try {
      const sent = await api.post<{ sent_to: string; expires_in?: number }>("/session/second-factor/email");
      setChallenge((c) => c && { ...c, sent_to: sent.sent_to, expires_in: sent.expires_in ?? c.expires_in });
      setResendIn(60);
    } catch (err) {
      if (err instanceof ApiError && isTooLong(err.status, err.detail)) return expire();
      fail(err);
    }
  };
  const back = () => {
    setDirection("back");
    setChallenge(null);
    setInbox(null);
    setCode("");
    setError("");
    setCodeResult(null);
    setNotice("");
  };

  const primaryFactors = challenge?.methods.filter((factor) => factor.name !== "recovery") ?? [];
  const showFactorChoices = choosingFactor && primaryFactors.length > 1;
  const hasRecovery = challenge?.methods.some((factor) => factor.name === "recovery") ?? false;
  const step = done ? "done" : challenge ? "factor" : inbox ? "inbox" : "start";
  return (
    <div className={look === "portal" ? "auth portal-auth" : "auth"}>
      <div className="auth-mesh" aria-hidden="true">
        <span />
      </div>
      <main className="auth-panel">
        <div className="auth-card" key={showFactorChoices ? "choices" : step} data-dir={direction}>
          <div className="row">
            <SignInBrand company={company} />
            <span className="spacer" />
            <LanguageSwitch />
            <ThemeButton />
          </div>
          {step === "done" && (
            <header className="auth-done" role="status">
              <SuccessCheck className="auth-done-check" />
              <h1>
                <TextReveal text={t.signedIn} />
              </h1>
            </header>
          )}
          {step === "start" && (
            <>
              {look === "portal" ? (
                <header>
                  {portalInfo?.name && <p className="small muted portal-auth-name">{p.of(portalInfo.name)}</p>}
                  <h1>
                    <TextReveal text={p.signInTitle} />
                  </h1>
                  <p>{p.signInText}</p>
                </header>
              ) : (
                <header>
                  {/* every title of these pages comes in word by word */}
                  <h1>
                    <TextReveal text={t.title} />
                  </h1>
                  <p>{t.text}</p>
                </header>
              )}
              {elsewhere && <Callout tone="info">{elsewhere}</Callout>}
              {notice && <Callout tone="info">{notice}</Callout>}
              {offerPasskey && (
                <div className="stack-sm">
                  <Button
                    size="lg"
                    block
                    icon={<Fingerprint size={18} />}
                    loading={busy === "passkey"}
                    onClick={passkeySignIn}
                  >
                    {pk.button}
                  </Button>
                  <p className="xsmall faint">{pk.hint}</p>
                </div>
              )}
              {options?.github && (
                <Button
                  size="lg"
                  block
                  className="github-button"
                  icon={<GitHubMark size={18} />}
                  loading={busy === "github"}
                  onClick={github}
                >
                  {t.github}
                </Button>
              )}
              {(options?.github || offerPasskey) && (
                <div className="auth-or" role="separator">
                  <span>{t.or}</span>
                </div>
              )}
              <form className="stack" onSubmit={submitPassword}>
                <Field label={t.email} htmlFor="username">
                  <div className="input-group">
                    <Mail />
                    <Input
                      id="username"
                      type="text"
                      inputMode="email"
                      dir="ltr"
                      autoCapitalize="none"
                      spellCheck={false}
                      placeholder="you@example.com"
                      autoComplete="username"
                      autoFocus
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      required
                    />
                  </div>
                </Field>
                <Field label={t.password} htmlFor="password">
                  <div className="input-group">
                    <Lock />
                    <Input
                      id="password"
                      type={showPassword ? "text" : "password"}
                      autoComplete="current-password"
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      required
                    />
                    <button
                      type="button"
                      className="pw-toggle"
                      aria-label={showPassword ? t.hidePassword : t.showPassword}
                      aria-pressed={showPassword}
                      aria-controls="password"
                      onClick={() => setShowPassword(!showPassword)}
                    >
                      {showPassword ? <EyeOff aria-hidden /> : <Eye aria-hidden />}
                    </button>
                  </div>
                </Field>
                {error && <Callout tone="danger">{error}</Callout>}
                <Button
                  type="submit"
                  variant="primary"
                  size="lg"
                  block
                  loading={busy === "password"}
                  className={shake ? "shake" : ""}
                >
                  {t.submit}
                </Button>
              </form>
              {options?.email_code && (
                <div className="auth-alt">
                  <Button variant="ghost" block icon={<KeyRound />} loading={busy === "code"} onClick={askCode}>
                    {t.sendCode}
                  </Button>
                  <p className="xsmall faint">{t.sendCodeHint}</p>
                </div>
              )}
              <ForgotPassword />
            </>
          )}
          {step === "inbox" && (
            <>
              <header>
                <h1>
                  <TextReveal text={t.inboxTitle} />
                </h1>
                <p>{t.inboxText(inbox!)}</p>
              </header>
              <OtpInput
                value={code}
                onChange={changeCode}
                onComplete={submitCode}
                shake={shake}
                state={codeResult ?? undefined}
              />
              {error && <Callout tone="danger">{error}</Callout>}
              <Button
                variant="primary"
                size="lg"
                block
                loading={busy === "verify"}
                disabled={!codeReady(code)}
                onClick={() => submitCode()}
              >
                {t.verify}
              </Button>
              <div className="row small">
                <Button variant="ghost" size="sm" icon={<ArrowLeft className="flip-rtl" />} onClick={back}>
                  {t.useAnother}
                </Button>
                <span className="spacer" />
                <Button variant="ghost" size="sm" disabled={resendIn > 0} onClick={askCode}>
                  {resendIn > 0 ? t.sendAgainIn(resendIn) : t.sendNew}
                </Button>
              </div>
            </>
          )}
          {step === "factor" && challenge && showFactorChoices && (
            <>
              <header>
                <h1>
                  <TextReveal text={t.chooseFactor} />
                </h1>
                <p>{t.chooseFactorText}</p>
              </header>
              <ul className="confirm-cards" role="list">
                {primaryFactors.map((factor, index) => (
                  <li key={factor.name}>
                    <button
                      type="button"
                      className="confirm-card"
                      autoFocus={index === 0}
                      onClick={() => {
                        setMethod(factor.name);
                        setCode("");
                        setError("");
                        setCodeResult(null);
                        setDirection("forward");
                        setChoosingFactor(false);
                        // the code is sent once the e-mail is chosen, not before (the server waits when there is a choice)
                        if (factor.name === "email" && !challenge.sent_to && resendIn === 0) void sendEmail();
                      }}
                    >
                      <span className="confirm-card-icon" aria-hidden="true">
                        {FACTOR_ICON[factor.name]}
                      </span>
                      <span className="confirm-card-words">
                        <b>{factor.name === "passkey" ? pk.method : (t.factors[factor.name] ?? factor.label)}</b>
                        <span>
                          {factor.name === "passkey" ? pk.text : factor.name === "email" ? t.emailCanSend : t.appText}
                        </span>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
              {hasRecovery && !otherWays && (
                <Button variant="ghost" size="sm" onClick={() => setOtherWays(true)}>
                  {t.otherWays}
                </Button>
              )}
              {hasRecovery && otherWays && (
                <section className="stack-sm" aria-label={t.otherWays}>
                  <h2 className="small muted">{t.otherWays}</h2>
                  <p className="small muted">{t.otherWaysText}</p>
                  <ul className="confirm-cards" role="list">
                    <li>
                      <button
                        type="button"
                        className="confirm-card"
                        autoFocus
                        onClick={() => {
                          setMethod("recovery");
                          setCode("");
                          setError("");
                          setCodeResult(null);
                          setDirection("forward");
                          setChoosingFactor(false);
                        }}
                      >
                        <span className="confirm-card-icon" aria-hidden="true">
                          <LifeBuoy />
                        </span>
                        <span className="confirm-card-words">
                          <b>{t.recoveryCode}</b>
                          <span>{t.recoveryCardText}</span>
                        </span>
                      </button>
                    </li>
                  </ul>
                  <p className="small muted">{t.lostAllFactors}</p>
                </section>
              )}
              <Button
                variant="ghost"
                size="sm"
                icon={<ArrowLeft className="flip-rtl" />}
                onClick={otherWays ? () => setOtherWays(false) : back}
              >
                {t.back}
              </Button>
            </>
          )}
          {step === "factor" && challenge && !showFactorChoices && (
            <>
              <header>
                <h1>
                  <TextReveal text={method === "passkey" ? pk.title : t.codeTitle} />
                </h1>
                <p>
                  {method === "passkey"
                    ? pk.text
                    : recovering
                      ? t.recoveryText
                      : method === "email"
                        ? challenge.sent_to
                          ? t.emailSent(challenge.sent_to)
                          : t.emailCanSend
                        : t.appText}
                </p>
              </header>
              {method === "passkey" ? null : recovering ? (
                <form
                  onSubmit={(e) => {
                    e.preventDefault();
                    submitCode();
                  }}
                >
                  <Field label={t.recoveryCode} htmlFor="recovery-code">
                    <div className="input-group">
                      <LifeBuoy />
                      <Input
                        id="recovery-code"
                        dir="ltr"
                        className={`mono ${shake ? "shake" : ""}`}
                        autoComplete="one-time-code"
                        autoCapitalize="none"
                        spellCheck={false}
                        placeholder="xxxxx-xxxxx"
                        maxLength={24}
                        autoFocus
                        value={code}
                        onChange={(e) => changeCode(e.target.value)}
                        data-code-state={codeResult ?? undefined}
                      />
                    </div>
                  </Field>
                </form>
              ) : (
                <OtpInput
                  value={code}
                  onChange={changeCode}
                  onComplete={submitCode}
                  shake={shake}
                  state={codeResult ?? undefined}
                />
              )}
              {error && <Callout tone="danger">{error}</Callout>}
              {method === "passkey" ? (
                <Button
                  variant="primary"
                  size="lg"
                  block
                  icon={<Fingerprint size={18} />}
                  loading={busy === "passkey"}
                  onClick={passkeyStep}
                >
                  {pk.use}
                </Button>
              ) : (
                <Button
                  variant="primary"
                  size="lg"
                  block
                  loading={busy === "verify"}
                  disabled={!codeReady(code)}
                  onClick={() => submitCode()}
                >
                  {t.verify}
                </Button>
              )}
              <div className="row small">
                <Button variant="ghost" size="sm" icon={<ArrowLeft className="flip-rtl" />} onClick={back}>
                  {t.back}
                </Button>
                <span className="spacer" />
                {primaryFactors.length > 1 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={busy !== ""}
                    onClick={() => {
                      setCode("");
                      setError("");
                      setCodeResult(null);
                      setDirection("back");
                      setChoosingFactor(true);
                      setOtherWays(false);
                    }}
                  >
                    {t.chooseAnotherFactor}
                  </Button>
                )}
                {challenge.methods.some((m) => m.name === "recovery") && (method === "totp" || recovering) && (
                  <Button
                    variant="ghost"
                    size="sm"
                    onClick={() => {
                      setMethod(recovering ? "totp" : "recovery");
                      setCode("");
                      setError("");
                      setCodeResult(null);
                    }}
                  >
                    {recovering ? t.useApp : t.lostPhone}
                  </Button>
                )}
                {method === "email" && (
                  <Button variant="ghost" size="sm" disabled={resendIn > 0} onClick={sendEmail}>
                    {resendIn > 0 ? t.sendAgainIn(resendIn) : challenge.sent_to ? t.sendNew : t.send}
                  </Button>
                )}
              </div>
              {recovering && <p className="small muted">{t.lostAllFactors}</p>}
            </>
          )}
        </div>
      </main>
      <Story company={company} />
    </div>
  );
}

/**
 * /login/github: where GitHub sends the browser back (the App's callback URL). It hands GitHub's one-time code and
 * the state to the panel, which signs in, asks for the second factor, or links the GitHub account to the account
 * that started from its account page.
 */
export function GitHubReturnPage() {
  const { data: portalInfo } = usePortal();
  const client = useQueryClient();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const [error, setError] = useState("");
  const [linking, setLinking] = useState(false);
  const toast = useToast();
  const t = useT(auth).github;
  useDocumentTitle([useT(common).pages.signingIn]);
  const started = useRef(false);

  useEffect(() => {
    if (started.current) return;
    started.current = true;
    const code = params.get("code");
    const state = params.get("state");
    if (params.get("error")) return setError(t.cancelled);
    if (!code || !state) return setError(t.missing);
    void (async () => {
      try {
        const answer = await api.post<FirstStep | { linked: string }>("/session/github/callback", { code, state });
        if ("linked" in answer) {
          setLinking(true);
          toast("success", t.linked(answer.linked));
          await client.invalidateQueries({ queryKey: keys.account });
          navigate("/account", { replace: true });
        } else if ("redirect" in answer) {
          // signed in at the other address (staff at the panel's, clients at the portal's): nothing started here
          const target = redirectTarget(answer.redirect);
          if (target) window.location.assign(target);
          else navigate("/login", { replace: true });
        } else if ("second_factor" in answer) {
          navigate("/login", { replace: true, state: { challenge: answer.second_factor } });
        } else {
          setCsrfToken(answer.csrf_token);
          startSession(client, answer);
          navigate("/", { replace: true, viewTransition: true });
        }
      } catch (err) {
        setError(errorText(err));
      }
    })();
  }, [params, client, navigate, t, toast]);

  return (
    <div className="auth">
      <main className="auth-panel">
        <div className="auth-card">
          <div className="row">
            <Brand to="/login" />
            <span className="spacer" />
            <LanguageSwitch />
          </div>
          {error ? (
            <>
              <header>
                <h1>
                  <TextReveal text={t.failed} />
                </h1>
                <p>{error}</p>
              </header>
              <div className="row-wrap">
                <Button variant="primary" onClick={() => navigate("/login", { replace: true })}>
                  {t.toSignIn}
                </Button>
                <Button variant="ghost" onClick={() => navigate("/account", { replace: true })}>
                  {t.toAccount}
                </Button>
              </div>
            </>
          ) : (
            <header className="row" aria-live="polite">
              <Spinner />
              <p>{linking ? t.linked("") : t.checking}</p>
            </header>
          )}
        </div>
      </main>
      <Story company={companyOf(portalInfo)} />
    </div>
  );
}
