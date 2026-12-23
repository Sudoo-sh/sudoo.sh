"""No test here looks a host name up."""

from __future__ import annotations

import ipaddress

import pytest

from sudoo.repos import guarded_git


@pytest.fixture(autouse=True)
def public_hosts(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(guarded_git, "_addresses", lambda host, port: [ipaddress.ip_address("93.184.216.34")])
