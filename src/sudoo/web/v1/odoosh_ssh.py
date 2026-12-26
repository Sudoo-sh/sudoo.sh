"""Moving from Odoo.sh over SSH: the key, the branch addresses, the test and the pull (projects/odoosh_ssh.py).

    GET    /api/v1/projects/<id>/odoosh-ssh                              the state: public key, notice, panel address,
                                                                         the fixed command list, branches (never the private key)
    POST   /api/v1/projects/<id>/odoosh-ssh/notice                       accept the first-use notice
    POST   /api/v1/projects/<id>/odoosh-ssh/key                          make the project's key pair (once)
    PUT    /api/v1/projects/<id>/odoosh-ssh/branches/<branch>            {"address": "1234@project-branch-1234.dev.odoo.com"}
    DELETE /api/v1/projects/<id>/odoosh-ssh/branches/<branch>
    POST   /api/v1/projects/<id>/odoosh-ssh/branches/<branch>/test       read the database name and the version
    POST   /api/v1/projects/<id>/odoosh-ssh/branches/<branch>/pull       {"instance": "<instance of that branch>"} -> 202
    GET    /api/v1/projects/<id>/odoosh-ssh/branches/<branch>/pull       the progress, and the upload when done

Off unless ODOOSH_SSH_ENABLED (403). The key, the notice and the addresses need projects.manage; the test and the pull
need instances.restore in the branch (and an Odoo.sh Admin role on the Odoo.sh side for production). A finished pull is
an upload of the instance's imports (/instances/<name>/imports/<id>), taken by the person who started it.
"""

from __future__ import annotations

from typing import NoReturn

from flask import Blueprint, Response, abort, g

from sudoo import projects
from sudoo.projects import access
from sudoo.projects import odoosh_ssh as ssh

from .. import validation as check
from .projects import _branch, _project, _refuse_unless
from .responses import ok

blueprint = Blueprint("odoosh_ssh", __name__)
BASE = "/projects/<project_id>/odoosh-ssh"


def _refuse(error: ssh.SshError) -> NoReturn:
    abort(error.status, error.message)


@blueprint.get(BASE)
def show(project_id: str) -> Response:
    project = _project(project_id, "instances.restore")
    _refuse_unless("instances.restore", project, f"read the SSH move of {project_id}")
    return ok(ssh.public_view(project_id))


@blueprint.post(BASE + "/notice")
def notice(project_id: str) -> Response:
    _project(project_id, "projects.manage")
    try:
        ssh.accept_notice(project_id, g.user["name"])
    except ssh.SshError as error:
        _refuse(error)
    return ok(ssh.public_view(project_id))


@blueprint.post(BASE + "/key")
def key(project_id: str) -> Response:
    _project(project_id, "projects.manage")
    try:
        ssh.make_key(project_id, g.user["name"])
    except ssh.SshError as error:
        _refuse(error)
    return ok(ssh.public_view(project_id), status=201)


@blueprint.put(BASE + "/branches/<path:branch>")
def put_address(project_id: str, branch: str) -> Response:
    _project(project_id, "projects.manage")
    name = _branch(branch)
    data = check.body()
    try:
        ssh.set_address(project_id, name, check.text(data, "address", max_length=300), g.user["name"])
    except ssh.SshError as error:
        _refuse(error)
    return ok(ssh.public_view(project_id))


@blueprint.delete(BASE + "/branches/<path:branch>")
def delete_address(project_id: str, branch: str) -> Response:
    _project(project_id, "projects.manage")
    try:
        ssh.remove_address(project_id, _branch(branch), g.user["name"])
    except ssh.SshError as error:
        _refuse(error)
    return ok(ssh.public_view(project_id))


def _restorer(project_id: str, branch: str) -> dict[str, object]:
    project = _project(project_id, "instances.restore")
    name = _branch(branch)
    _refuse_unless("instances.restore", project, f"use SSH for {name} in {project_id}", name)
    if not access.sees_branch(g.user, project, name):
        abort(404, "There is no such branch.")
    return project


@blueprint.post(BASE + "/branches/<path:branch>/test")
def test(project_id: str, branch: str) -> Response:
    _restorer(project_id, branch)
    try:
        return ok(ssh.test_connection(project_id, _branch(branch), g.user["name"]))
    except ssh.SshError as error:
        _refuse(error)


@blueprint.post(BASE + "/branches/<path:branch>/pull")
def pull(project_id: str, branch: str) -> Response:
    _restorer(project_id, branch)
    name = _branch(branch)
    data = check.body()
    instance = check.text(data, "instance", max_length=40)
    if instance not in projects.by_branch(project_id).get(name, []):
        abort(400, "Name an instance of this branch to receive the file.")
    try:
        return ok(ssh.start_pull(project_id, name, instance, g.user["name"]), status=202)
    except ssh.SshError as error:
        _refuse(error)


@blueprint.get(BASE + "/branches/<path:branch>/pull")
def pull_progress(project_id: str, branch: str) -> Response:
    _restorer(project_id, branch)
    found = ssh.pull_status(project_id, _branch(branch))
    if found is None:
        abort(404, "No pull has been started for this branch.")
    return ok({k: found.get(k) for k in ("state", "lines", "upload", "error")})
