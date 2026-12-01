"""Settings of off-site storage providers (OFFSITE_PROVIDER and each provider's own settings): defaults that keep the
earlier S3 behaviour, validation, secrets stored encrypted and never shown, and the offsite.configure permission."""

from __future__ import annotations

import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from flask.testing import FlaskClient
from pydantic import ValidationError

from sudoo import config
from sudoo.config import Settings, live, settings

Client = tuple[FlaskClient, dict[str, str]]

# PEM markers are put together here, so no file of the repository looks like it holds a private key
BEGIN, END = "-----BEGIN ", "-----END "
HOST_KEY = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl"
PRIVATE_KEY = (
    f"{BEGIN}OPENSSH PRIVATE KEY-----\n"
    "b3BlbnNzaC1rZXktdjEAAAAABG5vbmUAAAAEbm9uZQAAAAAAAAABAAAAMwAAAAtzc2gtZW\n"
    "QyNTUxOQAAACDjKqp5Fc65tEnRulDqKiy7Gm4B+QvaJFotHYdpfRiiZQAAAJgAAAAAAAAA\n"
    f"{END}OPENSSH PRIVATE KEY-----\n"
)
SERVICE_ACCOUNT = {
    "type": "service_account",
    "client_email": "backups@example-project.iam.gserviceaccount.com",
    "private_key": f"{BEGIN}PRIVATE KEY-----\nMIIB\n{END}PRIVATE KEY-----\n",
    "token_uri": "https://oauth2.googleapis.com/token",
}
SECRETS = (
    "offsite_sftp_password",
    "offsite_sftp_private_key",
    "offsite_webdav_password",
    "offsite_gdrive_service_account",
    "offsite_gdrive_client_secret",
    "offsite_gdrive_refresh_token",
)


@pytest.fixture(autouse=True)
def env_values() -> Iterator[None]:
    yield
    live.change(dict.fromkeys(live.overrides()))


def test_defaults_keep_s3_and_every_provider_setting_is_live() -> None:
    fresh = Settings()
    assert fresh.offsite_provider == "s3"  # an earlier .env (OFFSITE_ENDPOINT, OFFSITE_BUCKET...) keeps working
    assert (fresh.offsite_sftp_port, fresh.offsite_sftp_path) == (22, "sudoo-backups")
    assert not any(getattr(fresh, key) for key in SECRETS)
    for key in ("offsite_provider", "offsite_sftp_host", "offsite_webdav_url", "offsite_gdrive_folder_id", *SECRETS):
        assert key in config.OFFSITE_SETTINGS and key in config.EDITABLE
    assert set(SECRETS) <= set(config.SECRET)


def test_a_private_key_pasted_on_one_line_gets_its_lines_back() -> None:
    flat = " ".join(PRIVATE_KEY.split("\n"))
    assert Settings(offsite_sftp_private_key=flat).offsite_sftp_private_key == PRIVATE_KEY
    assert Settings(offsite_sftp_private_key=PRIVATE_KEY.replace("\n", "\\n")).offsite_sftp_private_key == PRIVATE_KEY


def test_host_keys_are_taken_from_a_keyscan_line() -> None:
    assert Settings(offsite_sftp_host_key=f"backup.example.com {HOST_KEY} a comment").offsite_sftp_host_key == HOST_KEY
    assert Settings(offsite_sftp_host_key=HOST_KEY).offsite_sftp_host_key == HOST_KEY


def test_a_drive_folder_address_gives_its_id() -> None:
    address = "https://drive.google.com/drive/folders/1AbCdEfGhIjKlMnOpQrStUv?usp=sharing"
    assert Settings(offsite_gdrive_folder_id=address).offsite_gdrive_folder_id == "1AbCdEfGhIjKlMnOpQrStUv"


def test_a_service_account_key_is_kept_compact() -> None:
    value = Settings(
        offsite_gdrive_service_account=json.dumps(SERVICE_ACCOUNT, indent=2)
    ).offsite_gdrive_service_account
    assert "\n  " not in value and json.loads(value) == SERVICE_ACCOUNT


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("offsite_provider", "ftp"),
        ("offsite_sftp_host", "-oProxyCommand=sh"),
        ("offsite_sftp_host", "host name"),
        ("offsite_sftp_port", 0),
        ("offsite_sftp_port", 70000),
        ("offsite_sftp_user", "-oProxyCommand"),
        ("offsite_sftp_private_key", "not a key"),
        (
            "offsite_sftp_private_key",
            f"{BEGIN}ENCRYPTED PRIVATE KEY-----\nAAAA\n{END}ENCRYPTED PRIVATE KEY-----",
        ),
        ("offsite_sftp_host_key", "ssh-ed25519"),
        ("offsite_sftp_host_key", "nonsense AAAA"),
        ("offsite_sftp_path", "../../etc"),
        ("offsite_sftp_path", "folder; rm -rf"),
        ("offsite_webdav_url", "http://dav.example.com/backups"),
        ("offsite_webdav_url", "https://user:pw@dav.example.com/backups"),
        ("offsite_webdav_url", "ftp://dav.example.com"),
        ("offsite_gdrive_folder_id", "short"),
        ("offsite_gdrive_service_account", "{not json"),
        ("offsite_gdrive_service_account", '{"type": "authorized_user"}'),
        ("offsite_gdrive_service_account", json.dumps({**SERVICE_ACCOUNT, "token_uri": "https://evil.example/t"})),
        ("offsite_gdrive_refresh_token", "one\ntwo"),
    ],
)
def test_wrong_values_are_refused(name: str, value: object) -> None:
    with pytest.raises(ValidationError):
        Settings(**{name: value})


def test_http_webdav_is_accepted_for_localhost_only() -> None:
    assert Settings(offsite_webdav_url="http://127.0.0.1:8080/dav/").offsite_webdav_url == "http://127.0.0.1:8080/dav"


def test_provider_secrets_are_stored_encrypted_and_never_shown(admin: Client) -> None:
    client, headers = admin
    values = {
        "offsite_provider": "sftp",
        "offsite_sftp_host": "backup.example.com",
        "offsite_sftp_user": "sudoo",
        "offsite_sftp_password": "sftp-pass-31415",
        "offsite_sftp_host_key": HOST_KEY,
        "offsite_webdav_password": "dav-pass-27182",
        "offsite_gdrive_refresh_token": "1//refresh-16180",
    }
    assert client.patch("/api/v1/settings", json=values, headers=headers).status_code == 200
    assert settings.offsite_provider == "sftp" and settings.offsite_sftp_password == "sftp-pass-31415"
    stored = (live.env.manager_dir / "settings.json").read_text()
    for key in ("offsite_sftp_password", "offsite_webdav_password", "offsite_gdrive_refresh_token"):
        assert values[key] not in stored and "encrypted" in json.loads(stored)[key]
    shown = {s["key"]: s for s in client.get("/api/v1/settings").get_json()["data"]}
    for key in SECRETS:
        assert shown[key]["secret"] is True
    assert shown["offsite_sftp_password"]["value"] is True and shown["offsite_sftp_private_key"]["value"] is False
    raw = client.get("/api/v1/audit?limit=20").get_data(as_text=True)
    assert "sftp-pass-31415" not in raw and "dav-pass-27182" not in raw and "refresh-16180" not in raw
    entry = next(e for e in client.get("/api/v1/audit?limit=20").get_json()["data"] if e["event"] == "settings changed")
    assert "OFFSITE_SFTP_PASSWORD=(set)" in entry["detail"] and "OFFSITE_PROVIDER=sftp" in entry["detail"]


def test_a_wrong_provider_value_is_refused_by_the_api(admin: Client) -> None:
    client, headers = admin
    wrong = client.patch("/api/v1/settings", json={"offsite_provider": "dropbox"}, headers=headers)
    assert wrong.status_code == 400 and "OFFSITE_PROVIDER" in wrong.get_json()["detail"]
    assert settings.offsite_provider == "s3"


def test_switching_providers_needs_the_settings_permissions(operator: Client) -> None:
    client, headers = operator  # neither settings.manage nor offsite.configure
    refused = client.patch("/api/v1/settings", json={"offsite_provider": "webdav"}, headers=headers)
    assert refused.status_code == 403 and settings.offsite_provider == "s3"


def test_every_provider_setting_is_documented_in_english_and_arabic() -> None:
    """The web app names and explains every provider setting in both languages (web/src/i18n/settings.ts)."""
    words = (Path(__file__).resolve().parent.parent / "web" / "src" / "i18n" / "settings.ts").read_text()
    for key in config.OFFSITE_SETTINGS:
        assert words.count(f"\n    {key}:") >= 4, key  # title and description, in English and in Arabic
