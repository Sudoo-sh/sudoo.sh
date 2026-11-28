"""Loading a starter data template into a new database (a step of instances/operations.create).

The template was checked when it was picked (starter_data.resolve) and is checked again here: one with problems is
never loaded. Its modules are installed first, then one `odoo shell` run sets the language and the company and creates
the records. The script is fixed: the template's content reaches it only as JSON (never as code), records are created
through Odoo's ORM, as the administrator, so Odoo's own checks apply. Anything that fails stops the step with Odoo's
own message (the instance is then deleted with its failed creation, as for any other step).
"""

from __future__ import annotations

import json
from typing import Any

from sudoo.core.jobs import Job, JobError
from sudoo.instances import odoo

from . import FIELDS, validate

DONE = "SUDOO STARTER DATA LOADED"

SCRIPT = """
import json
data = json.loads(PAYLOAD)
keys = {}


def value(raw):
    if isinstance(raw, dict) and 'ref' in raw:
        return keys[raw['ref']]
    if isinstance(raw, dict) and 'xmlid' in raw:
        return env.ref(raw['xmlid']).id
    return raw


code = data.get('language')
if code:
    lang = env['res.lang'].with_context(active_test=False).search([('code', '=', code)], limit=1)
    if not lang:
        raise ValueError('Odoo has no language ' + code)
    if hasattr(env['res.lang'], '_activate_lang'):
        env['res.lang']._activate_lang(code)
    else:
        lang.active = True
    env['base.language.install'].create({'lang_ids': [(6, 0, lang.ids)]}).lang_install()
    env.ref('base.user_admin').lang = code

company = data.get('company') or {}
if company:
    values = {}
    if company.get('name'):
        values['name'] = company['name']
    if company.get('country'):
        country = env['res.country'].search([('code', '=', company['country'])], limit=1)
        if not country:
            raise ValueError('Odoo has no country ' + company['country'])
        values['country_id'] = country.id
    if company.get('currency'):
        currency = env['res.currency'].with_context(active_test=False).search(
            [('name', '=', company['currency'])], limit=1
        )
        if not currency:
            raise ValueError('Odoo has no currency ' + company['currency'])
        currency.active = True
        values['currency_id'] = currency.id
    env.ref('base.main_company').write(values)

for record in data.get('records') or []:
    created = env[record['model']].create({field: value(raw) for field, raw in record['values'].items()})
    if record.get('key'):
        keys[record['key']] = created.id

env.cr.commit()
print(DONE, len(data.get('records') or []))
"""


def script(template: dict[str, Any]) -> str:
    """The odoo shell script that loads `template` (its content as a JSON string literal, never as code)."""
    payload = json.dumps(
        {key: template.get(key) for key in ("language", "company", "records")}, ensure_ascii=True, sort_keys=True
    )
    return f"PAYLOAD = {payload!r}\nDONE = {DONE!r}\n{SCRIPT}"


def apply(job: Job, name: str, db: str, template: dict[str, Any]) -> None:
    """Load the starter data of the instance's plan into database `db` (Odoo stopped, the database up)."""
    problems = validate({key: value for key, value in template.items() if key in FIELDS})
    if problems:
        first = problems[0]
        raise JobError(f"The starter data {template.get('name')} has problems ({first['where']}: {first['message']}).")
    job.step(f"Loading the starter data {template['name']}")
    modules = [str(module) for module in template.get("modules") or []]
    if modules:
        job.run(odoo.run_cmd(name, "-d", db, "-i", ",".join(modules), "--stop-after-init", "--no-http"), timeout=3600)
    if not (template.get("language") or template.get("company") or template.get("records")):
        job.note(f"Starter data {template['name']}: nothing to create beyond the database's own data.")
        return
    start = len(job.log)
    job.run(odoo.run_cmd(name, "shell", "-d", db, "--no-http"), timeout=3600, input=script(template))
    if DONE not in "".join(job.log[start:]):
        raise JobError(f"The starter data {template['name']} could not be loaded; Odoo's message is in the log.")
    job.note(f"Starter data {template['name']} loaded: {len(template.get('records') or [])} records.")
