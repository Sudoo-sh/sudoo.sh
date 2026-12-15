"""Inbound mail testing: an e-mail delivered into one staging or development instance only, through Odoo's own
incoming mail (mail.thread.message_process), to test aliases and ticket routing without a real mailbox.

MAIL_INBOUND_TEST switches it on (off by default). Each staging and development instance then has a test inbound
address, <instance>@MAIL_INBOUND_DOMAIN, shown on its Mail tab, and the panel's form delivers a test e-mail to one
of its aliases: the e-mail is built here and handed to the instance's Odoo, addressed to <alias>@<the instance's
alias domain>, so Odoo routes it exactly as it would route a real one. Production never gets one. Whatever Odoo sends
back (an acknowledgement, a notification) goes to the mail catcher like every e-mail of these instances, so it never
reaches a real contact.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings

ALIAS_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9._+-]{0,63}$")
SENDER_RE = re.compile(r"^[^@\s<>\"]{1,64}@[^@\s<>\"]{1,190}$")
BODY_MAX = 20000


def refusal(env: Mapping[str, str]) -> str | None:
    """Why the instance cannot get a test e-mail, or None."""
    from sudoo.instances import stages

    if not settings.mail_inbound_test:
        return "Inbound mail testing is switched off on this panel (MAIL_INBOUND_TEST)."
    if stages.is_production(env):
        return "Test e-mails are for staging and development instances, never production."
    return None


def address(name: str) -> str | None:
    """The instance's test inbound address, or None without MAIL_INBOUND_DOMAIN."""
    domain = settings.mail_inbound_domain.strip().lower()
    return f"{name}@{domain}" if domain else None


def clean(data: Mapping[str, Any]) -> dict[str, str]:
    """The form's fields, checked: alias, from, subject, body. Raises ValueError with the reason."""
    alias = str(data.get("alias") or "").strip()
    sender = str(data.get("from") or "").strip()
    subject = str(data.get("subject") or "").strip()
    body = str(data.get("body") or "")
    if not ALIAS_RE.fullmatch(alias):
        raise ValueError("The alias is the part before @ (letters, digits, dots, dashes), for example support.")
    if not SENDER_RE.fullmatch(sender):
        raise ValueError("The sender is one e-mail address, for example customer@example.com.")
    if not subject or len(subject) > 200 or "\n" in subject or "\r" in subject:
        raise ValueError("The subject is one line of at most 200 characters.")
    if len(body) > BODY_MAX:
        raise ValueError(f"The text is at most {BODY_MAX} characters.")
    return {"alias": alias, "from": sender, "subject": subject, "body": body}


def script(fields: Mapping[str, str]) -> str:
    """The Odoo shell script that builds the e-mail and hands it to Odoo's incoming mail. The fields are passed as
    one JSON text, never written into the code as code."""
    data = json.dumps(dict(fields))
    return (
        "import json\n"
        "from email.message import EmailMessage\n"
        "from email.utils import make_msgid\n"
        f"fields = json.loads({data!r})\n"
        "domain = env['ir.config_parameter'].sudo().get_param('mail.catchall.domain') or ''\n"
        "if not domain and 'mail.alias.domain' in env:\n"
        "    found = env['mail.alias.domain'].sudo().search([], limit=1)\n"
        "    domain = found.name or ''\n"
        "message = EmailMessage()\n"
        "message['From'] = fields['from']\n"
        "message['To'] = fields['alias'] + '@' + (domain or 'localhost')\n"
        "message['Subject'] = fields['subject']\n"
        "message['Message-Id'] = make_msgid(domain='sudoo.test')\n"
        "message.set_content(fields['body'] or ' ')\n"
        "try:\n"
        "    env['mail.thread'].sudo().message_process(False, message.as_bytes())\n"
        "    env.cr.commit()\n"
        "    print('SUDOO_INBOUND_DELIVERED')\n"
        "except Exception as error:\n"
        "    env.cr.rollback()\n"
        "    raise SystemExit('Odoo did not accept the e-mail: ' + str(error)[:300]) from None\n"
    )


def deliver(job: Any, name: str, fields: Mapping[str, str]) -> None:
    """The job: hand the test e-mail to the instance's Odoo."""
    from sudoo.instances import odoo

    db = odoo.databases(name)[0]
    job.step(f"Delivering a test e-mail to {fields['alias']} in {name}")
    job.run(odoo.run_cmd(name, "shell", "-d", db, "--no-http"), timeout=600, input=script(fields))
    job.note(f"Odoo received the test e-mail for {fields['alias']}: open the instance to see where it went.")
