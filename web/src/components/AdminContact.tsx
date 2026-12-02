// "Forgot your password? Contact the administrator." under the sign-in form (the panel's and the client portal's):
// the words "the administrator" open a small contact card with the administrator's name, e-mail and phone
// (ADMIN_CONTACT_*), each with its own action and a copy button. The details are asked for (GET /contact) only when
// the card opens, so the page itself shows no address or number.

import { Check, Copy, Mail, Phone, UserRound } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { errorText } from "@/api/client";
import { useAdminContact } from "@/api/queries";
import { Button, Callout, Spinner } from "@/components/app/basics";
import { MorphIcon } from "@/components/app/motion";
import { Modal } from "@/components/app/overlay";
import { useT } from "@/i18n";
import auth from "@/i18n/auth";

/** The name ADMIN_CONTACT_NAME has when nobody set it: not a name worth showing on the card. */
const UNNAMED = "the administrator";

/** The line under the sign-in form; its link opens the contact card. */
export function ForgotPassword() {
  const t = useT(auth).login;
  const [open, setOpen] = useState(false);
  return (
    <>
      <p className="faint small auth-forgot">
        {t.forgot} {t.contact.before}{" "}
        <button type="button" className="link-button" aria-haspopup="dialog" onClick={() => setOpen(true)}>
          {t.contact.link}
        </button>
        {t.contact.after}
      </p>
      {open && <AdminContactCard onClose={() => setOpen(false)} />}
    </>
  );
}

/** The contact card: only the details that are set; a plain sentence when none is. */
export function AdminContactCard({ onClose }: { onClose: () => void }) {
  const t = useT(auth).login.contact;
  const { data, error, isPending } = useAdminContact();
  const name = data?.name?.trim() && data.name.trim().toLowerCase() !== UNNAMED ? data.name.trim() : "";
  const email = data?.email?.trim() ?? "";
  const phone = data?.phone?.trim() ?? "";
  let body: ReactNode;
  if (isPending) body = <Spinner />;
  else if (error) body = <Callout tone="danger">{errorText(error)}</Callout>;
  else if (!name && !email && !phone) body = <p className="admin-contact-none">{t.none}</p>;
  else
    body = (
      <div className="admin-contact">
        {name && (
          <p className="admin-contact-name">
            <span className="admin-contact-avatar" aria-hidden="true">
              <UserRound />
            </span>
            <b>{name}</b>
          </p>
        )}
        {email && (
          <ContactRow
            icon={<Mail />}
            label={t.email}
            value={email}
            href={`mailto:${email}`}
            action={t.sendEmail}
            copyLabel={t.copyEmail}
          />
        )}
        {phone && (
          <ContactRow
            icon={<Phone />}
            label={t.phone}
            value={phone}
            href={`tel:${phone.replace(/[^\d+]/g, "")}`}
            action={t.call}
            copyLabel={t.copyPhone}
          />
        )}
      </div>
    );
  return (
    <Modal title={t.title} description={t.helper} onClose={onClose}>
      {body}
    </Modal>
  );
}

/** One way to reach the administrator: what it is, the value (always left to right), its action and a copy button. */
function ContactRow({
  icon,
  label,
  value,
  href,
  action,
  copyLabel,
}: {
  icon: ReactNode;
  label: string;
  value: string;
  href: string;
  action: string;
  copyLabel: string;
}) {
  const t = useT(auth).login.contact;
  const [copied, setCopied] = useState(false);
  const timer = useRef<number>(undefined);
  useEffect(() => () => window.clearTimeout(timer.current), []);
  const copy = async () => {
    await navigator.clipboard?.writeText(value).catch(() => undefined);
    setCopied(true);
    window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopied(false), 1400);
  };
  return (
    <div className="admin-contact-row">
      <span className="admin-contact-icon" aria-hidden="true">
        {icon}
      </span>
      <div className="admin-contact-value">
        <span className="xsmall faint">{label}</span>
        <span dir="ltr">{value}</span>
      </div>
      <div className="admin-contact-actions">
        <Button asChild variant="primary" size="sm">
          <a href={href}>{action}</a>
        </Button>
        <Button
          size="sm"
          onClick={copy}
          aria-label={`${copyLabel}: ${value}`}
          icon={<MorphIcon icons={{ copy: <Copy />, done: <Check /> }} active={copied ? "done" : "copy"} />}
        >
          <span aria-live="polite">{copied ? t.copied : t.copy}</span>
        </Button>
      </div>
    </div>
  );
}
