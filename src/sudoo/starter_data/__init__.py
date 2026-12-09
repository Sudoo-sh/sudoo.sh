"""Starter data: templates of the data a new instance's database starts with, and the rules of each project about them.

A template is a document in the storage (collection "starter_data", key: its id), made and changed in the panel (the
Starter data page; no files are edited by hand):

    id, name, description
    demo            the database gets Odoo's own sample data (demo data) of the modules installed
    language        a language installed and given to the administrator ("" for none), such as fr_FR or ar_001
    company         {"name", "country" (ISO code: SA), "currency" (ISO code: SAR)}: the main company, each optional
    modules         modules installed before the records are created (technical names)
    records         [{"model", "values", "key"?}]: records created in order. A value is text, a number, true, false or
                    null; {"ref": "<key>"} is the id of an earlier record of the template, {"xmlid": "module.name"}
                    the id of a record Odoo knows by that name (base.sa). Models of the system (ir.*, res.users,
                    res.groups, ...) and system fields (id, create_uid, ...) are refused: a template fills a database
                    with business data, it never changes who may do what
    versions        the Odoo versions it is meant for ([]: every version)
    content         "records_and_modules" (the default) or "modules_only": a modules-only template installs its modules
                    and creates no records (it has modules and no records)
    edition         "" (Community: fits Community and Enterprise instances, as Community modules are part of every
                    Enterprise database) or "enterprise" (Enterprise instances only)
    revision, created_at, created_by, changed_at, changed_by

The built-in template "sample" (Odoo's sample data and nothing else) always exists and cannot be changed.

Every template is checked (validate) when it is saved and again when it is used: a template with problems is never
loaded. preview() says what loading it does, step by step, without touching anything.

Rules (who may pick what) are per stage of a project (project["starter_data"][stage]) and per branch
(project["branches"][branch]["starter_data"]), each {"policy", "template", "allowed"}:

    policy "ask"     whoever creates an instance may pick one of the allowed templates, or none
           "always"  they must pick one of the allowed templates
           "lock"    the instance always gets `template`; nobody picks
    template         the template offered first ("always", "ask") or the only one ("lock")
    allowed          the templates people may pick ([]: every template)

A branch's own rule wins over its stage's, and a stage without a rule follows the panel's STARTER_DATA_POLICY ("ask"
or "always", every template allowed). Rules are set by people with projects.manage in the project (and the branch):
its tech and team leads. Others only pick from what the rule allows (resolve). Every change is audit-logged.
"""

from __future__ import annotations

import re
import time
from collections.abc import Mapping
from typing import Any

from sudoo.config import settings
from sudoo.core.odoo_args import parse_modules
from sudoo.core.shared import SharedLock
from sudoo.instances import odoo_apps, stages
from sudoo.instances.naming import slug
from sudoo.storage import Document, storage

COLLECTION = "starter_data"
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
MODEL_RE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+){1,5}$")
FIELD_RE = re.compile(r"^[a-z][a-z0-9_]{0,62}$")
KEY_RE = re.compile(r"^[a-z0-9_]{1,40}$")
XMLID_RE = re.compile(r"^[a-z0-9_]{1,64}\.[a-z0-9_]{1,128}$")
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(_[A-Z0-9]{2,4})?(@[a-z]{1,10})?$")
COUNTRY_RE = re.compile(r"^[A-Z]{2}$")
CURRENCY_RE = re.compile(r"^[A-Z]{3}$")
VERSION_RE = re.compile(r"^(saas-)?\d{1,3}\.\d{1,2}$")
POLICIES = ("ask", "always", "lock")
CONTENTS = ("records_and_modules", "modules_only")
EDITIONS = ("", "enterprise")
FORBIDDEN_MODELS = ("ir.", "res.users", "res.groups", "base.", "bus.", "auth_", "res.config", "mail.mail", "fetchmail.")
"""Models a template never writes: Odoo's system, accounts and access rights, outgoing mail."""
FORBIDDEN_FIELDS = frozenset(
    {"id", "create_uid", "create_date", "write_uid", "write_date", "password", "groups_id", "user_ids", "users",
     "share", "__last_update", "display_name"}
)  # fmt: skip
NAME_MAX = 60
DESCRIPTION_MAX = 2000
TEXT_MAX = 2000
FIELDS_MAX = 40
FIELDS = ("name", "description", "demo", "language", "company", "modules", "records", "versions", "content", "edition")
SAMPLE = "sample"
SAMPLE_TEMPLATE: Document = {
    "id": SAMPLE,
    "name": "Sample data",
    "description": "Odoo's own sample data (demo data) of the modules installed, and nothing else.",
    "demo": True,
    "language": "",
    "company": {},
    "modules": [],
    "records": [],
    "versions": [],
    "content": "records_and_modules",
    "edition": "",
    "revision": 0,
    "builtin": True,
}

LOCK = SharedLock("starter-data")  # every worker process: templates and the rules that name them change together


class StarterDataError(Exception):
    """A template or a rule that cannot be kept or used; the message is meant for people."""

    def __init__(self, message: str, status: int = 400, problems: list[dict[str, str]] | None = None) -> None:
        super().__init__(message)
        self.status = status
        self.problems = problems or []


# ---------------------------------------------------------------- reading


def all_templates() -> list[Document]:
    """The built-in template, then every template by name."""
    own = sorted(storage().all(COLLECTION).values(), key=lambda t: (str(t.get("name", "")).lower(), t["id"]))
    return [dict(SAMPLE_TEMPLATE), *own]


def get(template_id: str) -> Document | None:
    if template_id == SAMPLE:
        return dict(SAMPLE_TEMPLATE)
    return storage().get(COLLECTION, template_id) if template_id and ID_RE.match(template_id) else None


# ---------------------------------------------------------------- checking a template


def _problem(problems: list[dict[str, str]], where: str, message: str) -> None:
    problems.append({"where": where, "message": message})


def _value_problem(value: Any, keys: set[str]) -> str | None:
    if value is None or isinstance(value, bool | int | float):
        return None
    if isinstance(value, str):
        return f"at most {TEXT_MAX} characters" if len(value) > TEXT_MAX else None
    if isinstance(value, dict) and set(value) == {"ref"}:
        ref = value["ref"]
        return (
            None if isinstance(ref, str) and ref in keys else f"{str(ref)[:40]!r} is not the key of an earlier record"
        )
    if isinstance(value, dict) and set(value) == {"xmlid"}:
        xmlid = value["xmlid"]
        return None if isinstance(xmlid, str) and XMLID_RE.match(xmlid) else "not an external id such as base.sa"
    return 'text, a number, true, false, null, {"ref": "<key>"} or {"xmlid": "module.name"}'


def validate(data: Mapping[str, Any]) -> list[dict[str, str]]:
    """The problems of a template (empty: it can be saved and used): [{"where", "message"}]. Never raises."""
    problems: list[dict[str, str]] = []
    unknown = sorted(str(k) for k in set(data) - set(FIELDS) - {"revision", "id", "builtin"})
    for key in unknown[:5]:
        _problem(problems, key, f"unknown field; fields: {', '.join(FIELDS)}")
    name = data.get("name")
    if not isinstance(name, str) or not name.strip():
        _problem(problems, "name", "required")
    elif len(name.strip()) > NAME_MAX:
        _problem(problems, "name", f"at most {NAME_MAX} characters")
    description = data.get("description") or ""
    if not isinstance(description, str) or len(description) > DESCRIPTION_MAX:
        _problem(problems, "description", f"text of at most {DESCRIPTION_MAX} characters")
    if not isinstance(data.get("demo", False), bool):
        _problem(problems, "demo", "true or false")
    language = data.get("language") or ""
    if not isinstance(language, str) or (language and not LANGUAGE_RE.match(language)):
        _problem(problems, "language", "a language code such as fr_FR or ar_001")
    company = data.get("company") or {}
    if not isinstance(company, dict) or set(company) - {"name", "country", "currency"}:
        _problem(problems, "company", '{"name", "country", "currency"}')
    else:
        if not isinstance(company.get("name") or "", str) or len(company.get("name") or "") > 120:
            _problem(problems, "company.name", "text of at most 120 characters")
        if company.get("country") and not (
            isinstance(company["country"], str) and COUNTRY_RE.match(company["country"])
        ):
            _problem(problems, "company.country", "a two-letter country code such as SA")
        if company.get("currency") and not (
            isinstance(company["currency"], str) and CURRENCY_RE.match(company["currency"])
        ):
            _problem(problems, "company.currency", "a three-letter currency code such as SAR")
    modules = data.get("modules") or []
    try:
        parse_modules(modules if isinstance(modules, (list, str)) else [modules])
    except ValueError as error:
        _problem(problems, "modules", str(error))
    versions = data.get("versions") or []
    if not isinstance(versions, list) or any(not isinstance(v, str) or not VERSION_RE.match(v) for v in versions):
        _problem(problems, "versions", "Odoo versions such as 19.0")
    content = data.get("content") or CONTENTS[0]
    edition = data.get("edition") or ""
    if content not in CONTENTS:
        _problem(problems, "content", "records_and_modules or modules_only")
    if edition not in EDITIONS:
        _problem(problems, "edition", 'an empty value (Community) or "enterprise"')
    elif edition != "enterprise" and isinstance(modules, list):
        enterprise_note = odoo_apps.enterprise_message([m for m in modules if isinstance(m, str)], "template")
        if enterprise_note:
            _problem(problems, "modules", enterprise_note.rstrip(".") + " (choose the Enterprise edition)")
    records = data.get("records") or []
    if not isinstance(records, list):
        _problem(problems, "records", "a list of records")
        return problems
    if content == "modules_only":
        if records:
            _problem(problems, "records", "empty: a modules-only template creates no records")
        if not modules:
            _problem(problems, "modules", "at least one module: a modules-only template does nothing without them")
    if len(records) > settings.starter_data_max_records:
        _problem(problems, "records", f"at most {settings.starter_data_max_records} (STARTER_DATA_MAX_RECORDS)")
    keys: set[str] = set()
    for index, record in enumerate(records[: settings.starter_data_max_records]):
        where = f"records[{index + 1}]"
        if not isinstance(record, dict) or set(record) - {"model", "values", "key"}:
            _problem(problems, where, '{"model", "values", "key"?}')
            continue
        model = record.get("model")
        if not isinstance(model, str) or not MODEL_RE.match(model):
            _problem(problems, f"{where}.model", "a model name such as res.partner")
        elif model.startswith(FORBIDDEN_MODELS) or model in ("res.users", "res.groups"):
            _problem(problems, f"{where}.model", f"{model} is a system model; starter data never writes it")
        values = record.get("values")
        if not isinstance(values, dict) or not values:
            _problem(problems, f"{where}.values", "the fields of the record and their values")
        elif len(values) > FIELDS_MAX:
            _problem(problems, f"{where}.values", f"at most {FIELDS_MAX} fields")
        else:
            for field, value in values.items():
                if not isinstance(field, str) or not FIELD_RE.match(field):
                    _problem(problems, f"{where}.values", f"{str(field)[:40]!r} is not a field name")
                elif field in FORBIDDEN_FIELDS:
                    _problem(problems, f"{where}.values.{field}", "a system field; starter data never sets it")
                else:
                    wrong = _value_problem(value, keys)
                    if wrong:
                        _problem(problems, f"{where}.values.{field}", wrong)
        own_key = record.get("key")
        if own_key is not None:
            if not isinstance(own_key, str) or not KEY_RE.match(own_key):
                _problem(problems, f"{where}.key", "lower-case letters, digits and _ (at most 40)")
            elif own_key in keys:
                _problem(problems, f"{where}.key", f"{own_key} is the key of an earlier record already")
            else:
                keys.add(own_key)
    return problems


def cleaned(data: Mapping[str, Any], current: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """A template from `data` merged onto `current` (a change: keys left out are kept), checked. Raises
    StarterDataError with the problems."""
    merged = {key: value for key, value in dict(current or {}).items() if key in FIELDS}
    merged.update({key: value for key, value in data.items() if key != "revision"})
    problems = validate(merged)
    if problems:
        first = problems[0]
        raise StarterDataError(f"{first['where']}: {first['message']}.", 400, problems)
    company = merged.get("company") or {}
    return {
        "name": str(merged["name"]).strip(),
        "description": str(merged.get("description") or "").strip(),
        "demo": bool(merged.get("demo", False)),
        "language": str(merged.get("language") or ""),
        "company": {key: str(company[key]).strip() for key in ("name", "country", "currency") if company.get(key)},
        "modules": parse_modules(merged.get("modules") or []),
        "records": [
            {
                "model": record["model"],
                "values": dict(record["values"]),
                **({"key": record["key"]} if record.get("key") else {}),
            }
            for record in merged.get("records") or []
        ],
        "versions": list(dict.fromkeys(merged.get("versions") or [])),
        "content": merged.get("content") or CONTENTS[0],
        "edition": merged.get("edition") or "",
    }


def preview(template: Mapping[str, Any]) -> dict[str, Any]:
    """What loading the template does, without doing it: {"steps": [...], "models": {model: count}, "problems"}."""
    problems = validate({k: v for k, v in template.items() if k in FIELDS})
    steps: list[dict[str, Any]] = []
    if template.get("demo"):
        steps.append({"kind": "demo"})
    modules = list(template.get("modules") or [])
    if modules:
        steps.append({"kind": "modules", "modules": modules})
    if template.get("language"):
        steps.append({"kind": "language", "language": template["language"]})
    company = template.get("company") or {}
    if company:
        steps.append(
            {"kind": "company", **{key: company[key] for key in ("name", "country", "currency") if key in company}}
        )
    models: dict[str, int] = {}
    for record in template.get("records") or []:
        if isinstance(record, dict) and isinstance(record.get("model"), str):
            models[record["model"]] = models.get(record["model"], 0) + 1
    if models:
        steps.append({"kind": "records", "count": sum(models.values())})
    return {"steps": steps, "models": models, "problems": problems, "ok": not problems}


# ---------------------------------------------------------------- changing templates


def _new_id(name: str) -> str:
    base = slug(name)[:36].strip("-") or "starter"
    taken = set(storage().all(COLLECTION)) | {SAMPLE}
    found, counter = base, 2
    while found in taken:
        found, counter = f"{base[:33].strip('-')}-{counter}", counter + 1
    return found


def _name_taken(name: str, other_than: str = "") -> bool:
    return any(str(t.get("name", "")).lower() == name.lower() for t in all_templates() if t["id"] != other_than)


def create(data: Mapping[str, Any], user: str) -> Document:
    values = cleaned(data)
    with LOCK:
        if len(storage().all(COLLECTION)) >= settings.starter_data_max_templates:
            raise StarterDataError(
                f"This panel has {settings.starter_data_max_templates} templates already (STARTER_DATA_MAX_TEMPLATES).",
                409,
            )
        if _name_taken(values["name"]):
            raise StarterDataError(f"A template named {values['name']} exists already.", 409)
        now = round(time.time())
        template: Document = {
            "id": _new_id(values["name"]),
            **values,
            "revision": 1,
            "created_at": now,
            "created_by": user,
            "changed_at": now,
            "changed_by": user,
        }
        storage().put(COLLECTION, template["id"], template)
        return template


def change(template_id: str, data: Mapping[str, Any], user: str) -> tuple[Document, list[str]]:
    """Change the fields `data` names; with "revision", only while the template is still at that revision (409:
    someone changed it meanwhile). Returns the template and the fields changed."""
    if template_id == SAMPLE:
        raise StarterDataError("The built-in sample data template cannot be changed.", 409)
    revision = data.get("revision")
    if revision is not None and (not isinstance(revision, int) or isinstance(revision, bool)):
        raise StarterDataError("revision: the template's revision the change was made from (a whole number).")
    changed: list[str] = []
    with LOCK:

        def update(found: Document | None) -> Document:
            if found is None:
                raise StarterDataError("This template does not exist.", 404)
            if revision is not None and int(found.get("revision") or 0) != revision:
                raise StarterDataError(
                    f"{found['name']} was changed by {found.get('changed_by') or 'someone'} meanwhile. Reload it and "
                    "make your change again.",
                    409,
                )
            values = cleaned(data, found)
            if values["name"].lower() != str(found["name"]).lower() and _name_taken(values["name"], template_id):
                raise StarterDataError(f"A template named {values['name']} exists already.", 409)
            changed[:] = sorted(key for key in FIELDS if values.get(key) != found.get(key))
            if not changed:
                return found
            return {
                **found,
                **values,
                "revision": int(found.get("revision") or 0) + 1,
                "changed_at": round(time.time()),
                "changed_by": user,
            }

        template = storage().change(COLLECTION, template_id, update)
    assert template is not None
    return template, changed


def users_of(template_id: str) -> list[str]:
    """The rules that name the template: ["<project> <stage>", "<project> <branch>"]."""
    from sudoo import projects  # late: projects/ imports instances/

    found = []
    for project in projects.all_projects():
        for stage, rule in (project.get("starter_data") or {}).items():
            if _names(rule, template_id):
                found.append(f"{project['id']} {stage}")
        for branch, entry in sorted((project.get("branches") or {}).items()):
            if _names((entry or {}).get("starter_data"), template_id):
                found.append(f"{project['id']} {branch}")
    return found


def rules_naming(template_id: str) -> list[dict[str, Any]]:
    """Each rule that names the template, as its page shows it: {"project", "project_name", "stage" | "branch",
    "policy", "mandatory" (it is the rule's template), "locked" (policy lock), "changed_by", "changed_at"}."""
    from sudoo import projects

    found: list[dict[str, Any]] = []

    def add(project: Any, where: dict[str, str], rule: Any, by: Any, at: Any) -> None:
        if _names(rule, template_id):
            found.append({"project": project["id"], "project_name": project.get("name") or project["id"], **where,
                          "policy": rule["policy"], "mandatory": rule.get("template") == template_id,
                          "locked": rule["policy"] == "lock" and rule.get("template") == template_id,
                          "changed_by": by, "changed_at": at})  # fmt: skip

    for project in projects.all_projects():
        for stage, rule in sorted((project.get("starter_data") or {}).items()):
            add(project, {"stage": stage}, rule, (rule or {}).get("changed_by"), (rule or {}).get("changed_at"))
        for branch, entry in sorted((project.get("branches") or {}).items()):
            entry = entry or {}
            add(project, {"branch": branch}, entry.get("starter_data"), entry.get("starter_data_changed_by"),
                entry.get("starter_data_changed_at"))  # fmt: skip
    return found


def _names(rule: Any, template_id: str) -> bool:
    return isinstance(rule, dict) and (
        rule.get("template") == template_id or template_id in (rule.get("allowed") or [])
    )


def remove(template_id: str) -> None:
    """Delete a template no rule names (409 otherwise)."""
    if template_id == SAMPLE:
        raise StarterDataError("The built-in sample data template cannot be deleted.", 409)
    with LOCK:
        template = get(template_id)
        if template is None:
            raise StarterDataError("This template does not exist.", 404)
        used = users_of(template_id)
        if used:
            raise StarterDataError(
                f"{template['name']} is named by {len(used)} rule(s) ({', '.join(used[:5])}). Change them first.", 409
            )
        storage().delete(COLLECTION, template_id)


# ---------------------------------------------------------------- rules


def panel_rule() -> dict[str, Any]:
    return {"policy": settings.starter_data_policy, "template": None, "allowed": []}


def clean_rule(raw: Any) -> dict[str, Any] | None:
    """A rule sent to the API, checked: None (null: follow the stage, or the panel) or {"policy", "template",
    "allowed"}. The templates it names must exist and be valid. Raises StarterDataError."""
    if raw is None:
        return None
    if not isinstance(raw, dict) or set(raw) - {"policy", "template", "allowed"}:
        raise StarterDataError('A rule is {"policy", "template"?, "allowed"?}, or null.')
    policy = raw.get("policy")
    if policy not in POLICIES:
        raise StarterDataError(f"policy: {', '.join(POLICIES)}.")
    template = raw.get("template") or None
    allowed = raw.get("allowed") or []
    if not isinstance(allowed, list) or any(not isinstance(a, str) for a in allowed):
        raise StarterDataError("allowed: a list of template ids ([]: every template).")
    allowed = list(dict.fromkeys(allowed))
    if policy == "lock" and not template:
        raise StarterDataError('policy "lock" needs the template every instance gets.')
    for template_id in ([template] if template else []) + allowed:
        found = get(str(template_id))
        if found is None:
            raise StarterDataError(f"There is no template {str(template_id)[:40]!r}.", 404)
        if validate({k: v for k, v in found.items() if k in FIELDS}):
            raise StarterDataError(f"{found['name']} has problems; fix it on the Starter data page first.", 409)
    if template and allowed and template not in allowed:
        allowed.insert(0, template)  # the template offered first is always one people may pick
    return {"policy": policy, "template": template, "allowed": [] if policy == "lock" else allowed}


def effective(project: Mapping[str, Any] | None, branch: str, stage: str) -> dict[str, Any]:
    """The rule for a new instance of `branch` (of `stage`) with "source": "branch", "stage" or "panel"."""
    if project is not None:
        own = ((project.get("branches") or {}).get(branch) or {}).get("starter_data") if branch else None
        if isinstance(own, dict) and own.get("policy") in POLICIES:
            return {**panel_rule(), **own, "source": "branch"}
        staged = (project.get("starter_data") or {}).get(stage)
        if isinstance(staged, dict) and staged.get("policy") in POLICIES:
            return {**panel_rule(), **staged, "source": "stage"}
    return {**panel_rule(), "source": "panel"}


def choices(rule: Mapping[str, Any], version: str = "", edition: str = "") -> list[Document]:
    """The templates people may pick under `rule` (valid ones, for `version` and `edition` when given)."""
    if rule.get("policy") == "lock":
        found = get(str(rule.get("template") or ""))
        pool = [found] if found else []
    else:
        allowed = list(rule.get("allowed") or [])
        pool = [t for t in all_templates() if not allowed or t["id"] in allowed]
    return [t for t in pool if usable(t, version, edition) is None]


def usable(template: Mapping[str, Any], version: str = "", edition: str = "") -> str | None:
    """Why the template cannot be loaded now (problems, another Odoo version, an Enterprise template for a Community
    instance), or None. `edition` "" means it is not known: only "community" refuses an Enterprise template."""
    if not settings.starter_data_enabled:
        return "Starter data is turned off on this panel (STARTER_DATA_ENABLED)."
    problems = validate({k: v for k, v in template.items() if k in FIELDS})
    if problems:
        return f"{template['name']} has problems ({problems[0]['where']}: {problems[0]['message']})."
    versions = template.get("versions") or []
    if version and versions and version not in versions:
        return f"{template['name']} is meant for Odoo {', '.join(versions)}, not {version}."
    if edition == "community" and template.get("edition") == "enterprise":
        return f"{template['name']} needs an Enterprise instance."
    return None


UNSET: Any = object()
"""resolve(): nobody picked (the field was left out, or the panel creates the instance by itself)."""


def resolve(
    project: Mapping[str, Any] | None,
    branch: str,
    stage: str,
    version: str,
    requested: Any = UNSET,
    edition: str = "",
) -> Document | None:
    """The template a new instance gets, by its rule: `requested` is the template id picked (None or "": none; UNSET:
    nobody picked). Raises StarterDataError (400, 403 or 409) when the pick is not allowed."""
    if not settings.starter_data_enabled:
        if requested not in (UNSET, None, ""):
            raise StarterDataError("Starter data is turned off on this panel (STARTER_DATA_ENABLED).", 409)
        return None
    rule = effective(project, branch, stage)
    picked = requested not in (UNSET,)
    if rule["policy"] == "lock":
        if picked and requested not in (None, "", rule.get("template")):
            locked = get(str(rule.get("template") or ""))
            raise StarterDataError(
                f"This {'branch' if rule['source'] == 'branch' else 'stage'} always starts with "
                f"{locked['name'] if locked else rule.get('template')}; another template cannot be picked.",
                409,
            )
        chosen: str | None = rule.get("template")
    elif picked and requested in (None, ""):
        if rule["policy"] == "always":
            raise StarterDataError("Pick a starter data template: this stage always starts with one.", 400)
        chosen = None
    elif picked:
        if not isinstance(requested, str):
            raise StarterDataError("starter_data: a template id, or null for none.")
        allowed = list(rule.get("allowed") or [])
        if allowed and requested not in allowed:
            raise StarterDataError("This template is not one of those allowed here; pick another.", 403)
        chosen = requested
    else:
        chosen = rule.get("template")
        if chosen is None and rule["policy"] == "always":
            raise StarterDataError("Pick a starter data template: this stage always starts with one.", 400)
    if not chosen:
        return None
    template = get(chosen)
    if template is None:
        raise StarterDataError("The starter data template no longer exists; pick another.", 409)
    problem = usable(template, version, edition)
    if problem:
        raise StarterDataError(problem, 409)
    return template


def plan_entry(template: Mapping[str, Any]) -> dict[str, Any]:
    """What a new instance's plan keeps of the template (a copy: a change made while it is created does not count)."""
    return {
        "id": template["id"],
        "name": template["name"],
        "revision": int(template.get("revision") or 0),
        **{key: template.get(key) for key in ("demo", "language", "company", "modules", "records")},
    }


def set_rule(project_id: str, user: str, rule: dict[str, Any] | None, *, stage: str = "", branch: str = "") -> None:
    """Set (or clear: None) the rule of a stage or of a branch of a project, atomically (another rule changed at the
    same moment stays)."""
    from sudoo import projects

    if not branch and stage not in stages.STAGES:
        raise StarterDataError(f"stage: {', '.join(stages.STAGES)}.")

    def update(project: Document) -> Document:
        now = round(time.time())
        if branch:
            found = dict(project.get("branches") or {})
            entry = dict(found.get(branch) or {})
            if rule is None:
                entry.pop("starter_data", None)
            else:
                entry["starter_data"] = rule
            entry |= {"starter_data_changed_by": user, "starter_data_changed_at": now}
            found[branch] = entry
            project["branches"] = found
        else:
            staged = dict(project.get("starter_data") or {})
            if rule is None:
                staged.pop(stage, None)
            else:
                staged[stage] = {**rule, "changed_by": user, "changed_at": now}
            project["starter_data"] = staged
        return project

    with LOCK:  # a template deleted at the same moment is not named afterwards (remove() holds it too)
        if rule is not None:
            clean_rule({k: rule[k] for k in ("policy", "template", "allowed") if k in rule})
        projects.change(project_id, update)
