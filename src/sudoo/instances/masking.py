"""Personal data masked in copies: when production's data is copied into a staging or development instance, the copy's
names, e-mails, phones, addresses, bank accounts, VAT numbers and notes are replaced by fake values, inside the copy,
before anyone can open it.

Where: backups.neutralize() runs for every copy of another instance's data (a new staging instance, a rebuild from
production, a restore of another instance's backup, an import, an upgrade's test or rehearsal), with Odoo stopped; it
calls apply() before any code of the instance sees the data (before an upgrade's migration too:
backups.neutralize_first). apply() masks when the copy is a staging or development instance and masking is on: the
project's option mask_personal_data, else STAGING_MASK_PERSONAL_DATA (off by default). A copy into production is never
changed. When masking fails, the job fails before Odoo starts, so a half-masked copy is never served.

Rules: (model, field, kind). DEFAULT_RULES cover standard Odoo (contacts, their bank accounts, employees, leads,
e-mail addresses in messages and outgoing mail); a project adds its own (at most STAGING_MASK_RULES_MAX) and can
remove a standard one with the kind "keep". A model's table is its name with dots as underscores, as Odoo makes it; a
rule whose column does not exist, or is not a text column (a translatable field stored as jsonb), is skipped and the
report says so. User logins are never masked: people still sign in to the copy.

Values: each kind is a fixed function of the original value and a random salt drawn for the copy, md5(salt ||
lower(btrim(value))): the same person gets the same fake name or address in every table and every row, and the fake
cannot be traced back without the salt, which is never stored. Notes are emptied. Everything runs in one transaction.

The report (collection "masking_reports", key: the instance) keeps when, the rules applied with the rows changed, and
the rules skipped with why; never a value.
"""

from __future__ import annotations

import re
import secrets
import subprocess
import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core.jobs import Job, JobError
from sudoo.storage import Document, storage

COLLECTION = "masking_reports"
KINDS = ("name", "email", "phone", "street", "vat", "bank_account", "identifier", "note")
KEEP = "keep"  # a project's rule that removes a standard one
TEXT_TYPES = ("character varying", "text")
MODEL_RE = re.compile(r"^[a-z][a-z0-9_]*(?:\.[a-z0-9_]+)*$")
FIELD_RE = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
SALT_RE = re.compile(r"^[0-9a-f]{16,64}$")


def _rules(model: str, kind_by_field: Mapping[str, str]) -> list[dict[str, str]]:
    return [{"model": model, "field": field, "kind": kind} for field, kind in kind_by_field.items()]


DEFAULT_RULES: tuple[dict[str, str], ...] = tuple(
    _rules("res.partner", {
        "name": "name", "display_name": "name", "complete_name": "name", "email": "email",
        "email_normalized": "email", "phone": "phone", "mobile": "phone", "phone_sanitized": "phone",
        "street": "street", "street2": "street", "vat": "vat", "comment": "note",
    })
    + _rules("res.partner.bank", {"acc_number": "bank_account", "sanitized_acc_number": "bank_account",
                                  "acc_holder_name": "name"})
    + _rules("hr.employee", {
        "work_email": "email", "private_email": "email", "work_phone": "phone", "mobile_phone": "phone",
        "private_phone": "phone", "private_street": "street", "private_street2": "street",
        "identification_id": "identifier", "passport_id": "identifier", "ssnid": "identifier", "sinid": "identifier",
        "notes": "note",
    })
    + _rules("resource.resource", {"name": "name"})
    + _rules("crm.lead", {
        "contact_name": "name", "partner_name": "name", "email_from": "email", "email_normalized": "email",
        "phone": "phone", "mobile": "phone", "street": "street", "street2": "street", "description": "note",
    })
    + _rules("mail.message", {"email_from": "email"})
    + _rules("mail.mail", {"email_to": "email", "email_cc": "email", "body_html": "note"})
)  # fmt: skip


class MaskingError(Exception):
    """Rules the panel refuses; the message is meant for people."""


# ---------------------------------------------------------------- which copies, which rules


def option_of(project: Mapping[str, Any] | None) -> bool:
    if project is None:
        return bool(settings.staging_mask_personal_data)
    from sudoo import projects

    return bool(projects.option(project, "mask_personal_data"))


def applies(name: str) -> bool:
    """Whether a copy of other data into instance `name` is masked."""
    from sudoo import projects
    from sudoo.instances import stages, store

    env = store.read_env(name)
    if stages.of(env) not in (stages.STAGING, stages.DEVELOPMENT):
        return False
    project = projects.get(env.get("PROJECT", "")) if env.get("PROJECT") else None
    return option_of(project)


def check_rules(found: Any) -> list[dict[str, str]]:
    """A project's rules, checked: a list of {"model", "field", "kind"}. Raises MaskingError."""
    if not isinstance(found, list):
        raise MaskingError('"rules" is a list of {"model", "field", "kind"}.')
    if len(found) > int(settings.staging_mask_rules_max):
        raise MaskingError(f"A project may add at most {settings.staging_mask_rules_max} masking rules.")
    rules = []
    for rule in found:
        if not isinstance(rule, Mapping):
            raise MaskingError('Each rule is {"model", "field", "kind"}.')
        model, field, kind = (str(rule.get(k) or "").strip() for k in ("model", "field", "kind"))
        if not MODEL_RE.match(model) or len(model) > 120:
            raise MaskingError(f"{model[:60]!r} is not an Odoo model name (such as res.partner).")
        if not FIELD_RE.match(field):
            raise MaskingError(f"{field[:60]!r} is not an Odoo field name (such as email).")
        if kind not in (*KINDS, KEEP):
            raise MaskingError(f"{kind[:30]!r} is not a kind of value: {', '.join((*KINDS, KEEP))}.")
        rules.append({"model": model, "field": field, "kind": kind})
    return rules


def save_rules(project_id: str, found: Any) -> list[dict[str, str]]:
    from sudoo import projects

    rules = check_rules(found)
    projects.change(project_id, lambda p: {**p, "masking_rules": rules})
    return rules


def own_rules(project: Mapping[str, Any] | None) -> list[dict[str, str]]:
    return [dict(r) for r in ((project or {}).get("masking_rules") or [])]


def rules_for(project: Mapping[str, Any] | None) -> list[dict[str, str]]:
    """The standard rules with the project's: its own kinds win, "keep" removes a rule."""
    merged: dict[tuple[str, str], str] = {(r["model"], r["field"]): r["kind"] for r in DEFAULT_RULES}
    for rule in own_rules(project):
        merged[(rule["model"], rule["field"])] = rule["kind"]
    return [{"model": m, "field": f, "kind": k} for (m, f), k in merged.items() if k != KEEP]


# ---------------------------------------------------------------- the SQL


def table_of(model: str) -> str:
    return model.replace(".", "_")


def _expression(kind: str, column: str, salt: str) -> str:
    digest = f"md5('{salt}' || lower(btrim(\"{column}\")))"
    digits = f"translate(substr({digest}, 1, {{n}}), 'abcdef', '123456')"
    return {
        "name": f"'Person ' || upper(substr({digest}, 1, 6))",
        "email": f"'user-' || substr({digest}, 1, 12) || '@example.invalid'",
        "phone": "'+000 ' || " + digits.format(n=9),
        "street": f"'Street ' || upper(substr({digest}, 1, 5))",
        "vat": "'XX' || " + digits.format(n=10),
        "bank_account": "'XX00' || " + digits.format(n=16),
        "identifier": f"'ID-' || upper(substr({digest}, 1, 8))",
        "note": "NULL",
    }[kind]


def plan(
    rules: list[dict[str, str]], columns: Mapping[tuple[str, str], str], salt: str
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """(the statements to run, one per rule whose column exists and holds text; the rules skipped with why). Each
    statement answers the number of rows it changed."""
    if not SALT_RE.match(salt):
        raise ValueError("the salt is hexadecimal")
    planned, skipped = [], []
    for rule in rules:
        table, column = table_of(rule["model"]), rule["field"]
        if not MODEL_RE.match(rule["model"]) or not FIELD_RE.match(column) or rule["kind"] not in KINDS:
            skipped.append({**rule, "reason": "invalid"})
            continue
        found = columns.get((table, column))
        if found is None:
            skipped.append({**rule, "reason": "missing"})
            continue
        if found not in TEXT_TYPES:
            skipped.append({**rule, "reason": "not_text"})
            continue
        where = f'"{column}" IS NOT NULL' + ("" if rule["kind"] == "note" else f" AND \"{column}\" <> ''")
        if table == "res_partner":  # the companies' own contacts keep their name and details
            where += " AND id NOT IN (SELECT partner_id FROM res_company WHERE partner_id IS NOT NULL)"
        sql = (
            f'WITH masked AS (UPDATE "{table}" SET "{column}" = {_expression(rule["kind"], column, salt)} '
            f"WHERE {where} RETURNING 1) SELECT count(*) FROM masked;"
        )
        planned.append({**rule, "table": table, "sql": sql})
    return planned, skipped


def script(planned: list[dict[str, Any]]) -> str:
    return "BEGIN;\n" + "\n".join(p["sql"] for p in planned) + "\nCOMMIT;\n"


def columns_sql(rules: list[dict[str, str]]) -> str:
    tables = sorted({table_of(r["model"]) for r in rules if MODEL_RE.match(r["model"])})
    listed = ", ".join(f"'{t}'" for t in tables) or "''"
    return (
        "SELECT table_name || '|' || column_name || '|' || data_type FROM information_schema.columns "
        f"WHERE table_schema = 'public' AND table_name IN ({listed})"
    )


# ---------------------------------------------------------------- applying it


def _psql(name: str, db: str, sql: str) -> str:
    """Run `sql` in database `db` of instance `name`; its output (rows only). Raises JobError."""
    from sudoo import engines

    cmd = engines.of(name).exec_cmd(name, "db", "psql", "-q", "-X", "-tA", "-v", "ON_ERROR_STOP=1", "-U", "odoo",
                                    "-d", db, "-c", sql)  # fmt: skip
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=3600, check=False)  # noqa: S603
    except (OSError, subprocess.TimeoutExpired) as error:
        raise JobError(f"psql did not run: {error}") from error
    if done.returncode != 0:
        raise JobError(done.stderr.strip()[-300:] or "psql failed")
    return done.stdout


def apply(job: Job, name: str, db: str, quiet: bool = False) -> dict[str, Any] | None:
    """Mask the copy in database `db` of instance `name` when it applies; the report (kept), or None. `quiet`: the copy is
    masked again later, so nothing is reported now."""
    if not applies(name):
        return None
    from sudoo import projects
    from sudoo.instances import store

    env = store.read_env(name)
    project = projects.get(env.get("PROJECT", "")) if env.get("PROJECT") else None
    rules = rules_for(project)
    job.write("Masking personal data in the copy\n")
    try:
        found = _psql(name, db, columns_sql(rules))
        columns = {}
        for line in found.splitlines():
            parts = line.strip().split("|")
            if len(parts) == 3:
                columns[(parts[0], parts[1])] = parts[2]
        planned, skipped = plan(rules, columns, secrets.token_hex(16))
        counts = _psql(name, db, script(planned)).split() if planned else []
    except JobError as error:
        raise JobError(
            f"Masking the personal data of the copy failed ({error}), so the copy was not opened. Try again, or ask "
            "your administrator to look at the masking rules."
        ) from error
    if quiet:
        return None
    applied = [
        {"model": p["model"], "field": p["field"], "kind": p["kind"], "rows": int(c) if c.isdigit() else 0}
        for p, c in zip(planned, counts, strict=False)
    ]
    report = {
        "instance": name,
        "at": time.time(),
        "rules": applied,
        "skipped": [{k: s[k] for k in ("model", "field", "kind", "reason")} for s in skipped],
        "masked_rows": sum(r["rows"] for r in applied),
        "masked_columns": len(applied),
        "project_rules": len(own_rules(project)),
    }
    storage().put(COLLECTION, name, report)
    job.note(
        f"Personal data masked in the copy: {report['masked_rows']} values in {report['masked_columns']} fields "
        f"({len(skipped)} rules did not apply to this database). The Overview tab shows what was masked."
    )
    from sudoo.core import audit

    audit.record(job.user, None, "personal data masked in a copy", name,
                 detail=f"{report['masked_rows']} values in {report['masked_columns']} fields")  # fmt: skip
    return report


def report(name: str) -> Document | None:
    return storage().get(COLLECTION, name)


def forget(name: str) -> None:
    storage().delete(COLLECTION, name)
