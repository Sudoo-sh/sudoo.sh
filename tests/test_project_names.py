"""Project names (projects/__init__.py): the name people read is unique in the panel, compared in any case after NFKC
and with spaces collapsed; checked under the projects' lock, so two creations or renames at the same moment cannot
both take one name. A project without a given name is named after its repository ("daet-kall" -> "Daet Kall")."""

from __future__ import annotations

import threading
import time
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from flask.testing import FlaskClient

from sudoo import projects
from sudoo.storage import storage

Client = tuple[FlaskClient, dict[str, str]]


@pytest.fixture(autouse=True)
def forget_projects() -> Iterator[list[str]]:
    """Every project a test makes is removed again (the storage is shared by the whole run)."""
    before = set(storage().all(projects.COLLECTION))
    yield []
    for project_id in set(storage().all(projects.COLLECTION)) - before:
        storage().delete(projects.COLLECTION, project_id)


def _repository() -> str:
    return f"Acme/names-{uuid.uuid4().hex[:8]}"


def _create(name: str = "", repository: str | None = None) -> dict[str, Any]:
    return projects.create(
        repository=repository or _repository(),
        odoo_version="18.0",
        edition="community",
        origin="linked",
        user="t",
        name=name,
    )


def test_the_default_name_is_the_repositorys_in_words() -> None:
    assert projects.friendly_name("Acme/daet-kall") == "Daet Kall"
    assert projects.friendly_name("odoo_17.addons") == "Odoo 17 Addons"
    assert projects.friendly_name("Owner/ERP") == "ERP"
    tag = str(uuid.uuid4().int)[:6]
    made = _create(repository=f"Acme/daet-kall-{tag}")
    assert made["name"] == f"Daet Kall {tag}" and made["id"] == f"daet-kall-{tag}"


def test_names_are_compared_after_nfkc_in_any_case_with_spaces_collapsed() -> None:
    assert projects.clean_name("  Daet   Kall \t") == "Daet Kall"
    assert projects.normal_name("DAET kall") == projects.normal_name("daet  KALL")
    assert projects.normal_name("Ｄａｅｔ Ｋａｌｌ") == projects.normal_name("Daet Kall")  # full-width letters
    assert projects.normal_name("ﻣﺸﺮﻭﻉ") == projects.normal_name("مشروع")  # Arabic presentation forms
    tag = str(uuid.uuid4().int)[:6]
    first = _create(f"Daet Kall {tag}")
    for same in (f"daet kall {tag}", f"  DAET   Kall {tag.upper()} ", f"Ｄａｅｔ Ｋａｌｌ {tag}"):
        with pytest.raises(projects.NameTaken):
            _create(same)
    assert projects.name_owner(f"daet kall {tag}") == first["id"]
    assert projects.name_owner(f"daet kall {tag}", except_id=first["id"]) is None
    assert _create(f"Daet Kall {tag} two")["name"] == f"Daet Kall {tag} two"


def test_a_default_name_another_project_has_gets_the_owner_or_a_number() -> None:
    tag = str(uuid.uuid4().int)[:6]
    one = _create(repository=f"Acme/shop-{tag}")
    two = _create(repository=f"Other/shop-{tag}")
    three = _create(repository=f"Other/Shop_{tag}")
    assert one["name"] == f"Shop {tag}"
    assert two["name"] == f"Shop {tag} (Other)"
    assert three["name"] == f"Shop {tag} 2"


def test_rename_refuses_another_projects_name_but_keeps_its_own() -> None:
    tag = str(uuid.uuid4().int)[:6]
    first, second = _create(f"Alpha {tag}"), _create(f"Beta {tag}")
    with pytest.raises(projects.NameTaken):
        projects.rename(second["id"], f"ALPHA  {tag}")
    assert projects.rename(second["id"], f"beta {tag}")["name"] == f"beta {tag}"  # type: ignore[index]
    assert projects.rename(first["id"], f"Gamma {tag}")["name"] == f"Gamma {tag}"  # type: ignore[index]
    assert projects.rename(second["id"], f"Alpha {tag}")["name"] == f"Alpha {tag}"  # type: ignore[index]


def test_two_projects_that_shared_a_name_before_the_rule_keep_working() -> None:
    tag = str(uuid.uuid4().int)[:6]
    first = _create(f"Old {tag}")
    second = _create(f"Other {tag}")
    storage().change(projects.COLLECTION, second["id"], lambda p: {**(p or {}), "name": f"old {tag}"})
    # an unchanged name is not checked again; any other change of the project still works
    assert projects.rename(second["id"], f"OLD {tag}")["name"] == f"OLD {tag}"  # type: ignore[index]
    assert projects.rename(first["id"], f"Old {tag}")["name"] == f"Old {tag}"  # type: ignore[index]
    with pytest.raises(projects.NameTaken):  # a new project cannot take it
        _create(f"old {tag}")
    assert projects.rename(first["id"], f"New {tag}")["name"] == f"New {tag}"  # type: ignore[index]
    with pytest.raises(projects.NameTaken):  # nor can one take it back once it changed
        projects.rename(first["id"], f"OLD {tag}")


def _slow_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """Make the look for a taken name slow, so two callers would both see it free without the lock."""
    real = projects.name_owner

    def slow(name: str, except_id: str | None = None) -> str | None:
        found = real(name, except_id)
        time.sleep(0.2)
        return found

    monkeypatch.setattr(projects, "name_owner", slow)


def _race(*calls: Any) -> list[Any]:
    gate = threading.Barrier(len(calls))
    results: list[Any] = [None] * len(calls)

    def run(index: int) -> None:
        gate.wait()
        try:
            results[index] = calls[index]()
        except projects.NameTaken as refusal:
            results[index] = refusal

    threads = [threading.Thread(target=run, args=(n,)) for n in range(len(calls))]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    return results


def test_two_creations_at_the_same_moment_cannot_take_one_name(monkeypatch: pytest.MonkeyPatch) -> None:
    _slow_lookup(monkeypatch)
    tag = str(uuid.uuid4().int)[:6]
    results = _race(lambda: _create(f"Race {tag}"), lambda: _create(f"race  {tag.upper()}"))
    made = [r for r in results if isinstance(r, dict)]
    refused = [r for r in results if isinstance(r, projects.NameTaken)]
    assert len(made) == 1 and len(refused) == 1
    names = [projects.normal_name(p["name"]) for p in storage().all(projects.COLLECTION).values()]
    assert names.count(projects.normal_name(f"Race {tag}")) == 1


def test_two_renames_at_the_same_moment_cannot_take_one_name(monkeypatch: pytest.MonkeyPatch) -> None:
    tag = str(uuid.uuid4().int)[:6]
    first, second = _create(f"One {tag}"), _create(f"Two {tag}")
    _slow_lookup(monkeypatch)
    results = _race(
        lambda: projects.rename(first["id"], f"Same {tag}"), lambda: projects.rename(second["id"], f"SAME {tag}")
    )
    assert sum(isinstance(r, projects.NameTaken) for r in results) == 1
    names = sorted(str(projects.get(p["id"])["name"]) for p in (first, second))  # type: ignore[index]
    assert sum(projects.normal_name(n) == projects.normal_name(f"Same {tag}") for n in names) == 1


def test_a_rename_and_a_creation_at_the_same_moment_cannot_take_one_name(monkeypatch: pytest.MonkeyPatch) -> None:
    tag = str(uuid.uuid4().int)[:6]
    first = _create(f"Before {tag}")
    _slow_lookup(monkeypatch)
    results = _race(lambda: projects.rename(first["id"], f"Shared {tag}"), lambda: _create(f"shared {tag}"))
    assert sum(isinstance(r, projects.NameTaken) for r in results) == 1


def test_the_api_answers_409_in_the_callers_language_and_checks_while_typing(admin: Client) -> None:
    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    first, second = _create(f"Daet Kall {tag}"), _create(f"Other {tag}")
    check = client.get(f"/api/v1/projects/name-check?name=daet%20%20KALL%20{tag}", headers=headers).get_json()["data"]
    assert (
        check["available"] is False
        and check["name"] == f"daet KALL {tag}"
        and "Choose another name" in check["message"]
    )
    mine = client.get(f"/api/v1/projects/name-check?name=DAET kall {tag}&project={first['id']}", headers=headers)
    assert mine.get_json()["data"]["available"] is True  # its own name, in another case
    free = client.get(f"/api/v1/projects/name-check?name=Brand new {tag}", headers=headers).get_json()["data"]
    assert free == {"name": f"Brand new {tag}", "available": True, "message": None}
    assert client.get("/api/v1/projects/name-check?name=%20", headers=headers).status_code == 400

    renamed = client.patch(f"/api/v1/projects/{second['id']}", json={"name": f" daet  kall {tag}"}, headers=headers)
    assert renamed.status_code == 409 and "Choose another name" in renamed.get_json()["detail"]
    assert projects.get(second["id"])["name"] == f"Other {tag}"  # type: ignore[index]
    ok = client.patch(f"/api/v1/projects/{second['id']}", json={"name": f"  Other   {tag} "}, headers=headers)
    assert ok.status_code == 200 and ok.get_json()["data"]["name"] == f"Other {tag}"

    client.patch("/api/v1/account", json={"language": "ar"}, headers=headers)
    try:
        refused = client.patch(f"/api/v1/projects/{second['id']}", json={"name": f"Daet Kall {tag}"}, headers=headers)
        assert refused.status_code == 409 and "اختر اسمًا آخر" in refused.get_json()["detail"]
    finally:
        client.patch("/api/v1/account", json={"language": None}, headers=headers)


def test_creating_a_project_with_a_taken_name_answers_409(admin: Client, monkeypatch: pytest.MonkeyPatch) -> None:
    from sudoo.repos import github

    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    _create(f"Taken {tag}")
    monkeypatch.setattr(github, "heads", lambda address: ({"main": "a" * 40}, "main", None))
    body = {"repository": f"Acme/taken-{tag}", "odoo_version": "18.0", "edition": "community"}
    refused = client.post("/api/v1/projects", json={**body, "name": f"TAKEN {tag}"}, headers=headers)
    assert refused.status_code == 409 and "Choose another name" in refused.get_json()["detail"]
    assert projects.by_repository(f"Acme/taken-{tag}") is None
    made = client.post("/api/v1/projects", json=body, headers=headers)  # no name: a free one from the repository
    assert made.status_code == 201 and made.get_json()["data"]["name"] == f"Taken {tag} (Acme)"


def test_the_sign_in_page_gets_the_companys_name_and_logo(app: Any) -> None:
    from sudoo.sales import brand

    client = app.test_client()
    shown = client.get("/api/v1/portal").get_json()["data"]
    assert set(shown["company"]) == {"name", "logo_url"}
    before = brand.get()
    try:
        storage().put(brand.COLLECTION, brand.KEY, {**before, "name": "Partner Co"})
        assert client.get("/api/v1/portal").get_json()["data"]["company"]["name"] == "Partner Co"
    finally:
        if before:
            storage().put(brand.COLLECTION, brand.KEY, before)
        else:
            storage().delete(brand.COLLECTION, brand.KEY)


def test_the_list_shows_each_projects_last_deploy_of_the_branches_the_caller_sees(admin: Client) -> None:
    from sudoo.projects import builds

    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    made = _create(f"Deployed {tag}")
    old = {
        "id": f"b1-{tag}",
        "type": "build",
        "project": made["id"],
        "branch": "dev",
        "status": "success",
        "at": 100,
        "finished_at": 200,
        "by": "omar",
        "commit": {"sha": "a" * 40, "subject": "Old", "author": "Omar"},
    }
    new = {**old, "id": f"b2-{tag}", "branch": "main", "status": "failed", "finished_at": 300,
           "commit": {"sha": "b" * 40, "subject": "New", "author": "Sara"}}  # fmt: skip
    for entry in (old, new):
        builds.add_entry(dict(entry))
    try:
        listed = client.get("/api/v1/projects", headers=headers).get_json()["data"]
        shown = next(p for p in listed if p["id"] == made["id"])["last_deploy"]
        assert shown["branch"] == "main" and shown["status"] == "failed" and shown["commit"]["subject"] == "New"
        one = client.get(f"/api/v1/projects/{made['id']}", headers=headers).get_json()["data"]["last_deploy"]
        assert one == shown
        assert builds.latest_builds(made["id"])[made["id"]]["dev"]["id"] == old["id"]
    finally:
        builds.forget_project(made["id"])
    nothing = client.get("/api/v1/projects", headers=headers).get_json()["data"]
    assert next(p for p in nothing if p["id"] == made["id"])["last_deploy"] is None


def test_a_store_workspace_gets_a_free_name_and_shows_its_customer(admin: Client) -> None:
    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    _create(f"Gaza Sweets {tag}")
    made, new = projects.create_workspace(
        workspace_id=str(uuid.uuid4()), name=f"gaza  sweets {tag}", product="retail-pos",
        repository="Acme/retail-pos", branch="19.0", odoo_version="19.0", user="api:store",
        customer_name="Gaza Sweets Co",
    )  # fmt: skip
    assert new and made["name"] == f"gaza sweets {tag} 2"
    listed = client.get("/api/v1/projects", headers=headers).get_json()["data"]
    shown = next(p for p in listed if p["id"] == made["id"])
    assert shown["workspace"] == {"customer": "Gaza Sweets Co", "product": "retail-pos"}
    assert next(p for p in listed if p["name"] == f"Gaza Sweets {tag}")["workspace"] is None


HIDDEN = ["‮", "​", "‏", "⁦", "﻿", "؜", "\u0007", " "]
"""Right-to-left override, zero-width space, right-to-left mark, left-to-right isolate, zero-width no-break space,
Arabic letter mark, a bell, a line separator: invisible, or turning the text around."""


@pytest.mark.parametrize("hidden", HIDDEN)
def test_a_project_name_with_invisible_or_direction_characters_is_refused(admin: Client, hidden: str) -> None:
    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    made = _create(f"Plain {tag}")
    url = f"/api/v1/projects/{made['id']}"
    refused = client.patch(url, json={"name": f"Inv{hidden}oice {tag}"}, headers=headers)
    assert refused.status_code == 400 and refused.mimetype == "application/problem+json"
    assert "invisible" in refused.get_json()["detail"]
    assert projects.get(made["id"])["name"] == f"Plain {tag}"  # type: ignore[index]
    checked = client.get(f"/api/v1/projects/name-check?name=Inv{hidden}oice {tag}", headers=headers)
    assert checked.status_code == 400 and "invisible" in checked.get_json()["detail"]


def test_arabic_project_names_stay_allowed_and_the_refusal_is_said_in_arabic(admin: Client) -> None:
    client, headers = admin
    tag = str(uuid.uuid4().int)[:6]
    made = _create(f"Plain {tag}")
    url = f"/api/v1/projects/{made['id']}"
    arabic = client.patch(url, json={"name": f"مشروع المبيعات {tag}"}, headers=headers)
    assert arabic.status_code == 200 and arabic.get_json()["data"]["name"] == f"مشروع المبيعات {tag}"
    client.patch("/api/v1/account", json={"language": "ar"}, headers=headers)
    try:
        refused = client.patch(url, json={"name": f"مشروع‮ {tag}"}, headers=headers)
        assert refused.status_code == 400 and "غير مرئية" in refused.get_json()["detail"]
    finally:
        client.patch("/api/v1/account", json={"language": None}, headers=headers)


def test_names_made_elsewhere_lose_their_invisible_characters() -> None:
    """A Workspace named after a store order, a project adopted from an instance: no API field checked them."""
    assert projects.clean_name("Inv‮oice​ Shop⁦") == "Invoice Shop"
    assert projects.clean_name("مشروع‏ المبيعات") == "مشروع المبيعات"


def test_people_names_refuse_the_same_characters(admin: Client) -> None:
    """A person's first and last name are read next to projects everywhere: the same check applies."""
    from sudoo import accounts

    client, headers = admin
    before = client.get("/api/v1/account", headers=headers).get_json()["data"]["first_name"]
    refused = client.patch("/api/v1/account", json={"first_name": "Ad‮a"}, headers=headers)
    assert refused.status_code == 400 and "invisible" in refused.get_json()["detail"]
    assert accounts.profile_problem({"last_name": "Lov​elace"}) is not None
    assert accounts.profile_problem({"first_name": "يوسف", "last_name": "الصباح"}) is None
    assert client.get("/api/v1/account", headers=headers).get_json()["data"]["first_name"] == before
