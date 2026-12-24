"""Addresses of repositories that people type in are asked only at public hosts, and only at the address that was
checked. A real git talks to a server on this machine here."""

from __future__ import annotations

import datetime
import http.server
import ipaddress
import socket
import ssl
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from sudoo.core.jobs import JobError
from sudoo.repos import guarded_git

HOST = "git.shop.example"
PUBLIC = "93.184.216.34"


def answers(monkeypatch: pytest.MonkeyPatch, *addresses: str) -> None:
    def getaddrinfo(host: str, port: object, *_: object, **__: object) -> list[object]:
        if not addresses:
            raise socket.gaierror
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (one, 443)) for one in addresses]

    monkeypatch.setattr(guarded_git.socket, "getaddrinfo", getaddrinfo)


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.1.2.3", "192.168.1.5", "172.17.0.1", "100.64.0.1", "169.254.169.254", "0.0.0.0", "::1", "fd00::1",
     "fe80::1", "::ffff:10.0.0.1", "64:ff9b::7f00:1"],
)  # fmt: skip
def test_a_host_inside_is_not_asked(address: str, monkeypatch: pytest.MonkeyPatch) -> None:
    for found in ([address], [PUBLIC, address]):  # one inside among several is enough
        answers(monkeypatch, *found)
        with pytest.raises(JobError, match="private or local") as refused:
            guarded_git.options(f"https://{HOST}/team/app")
        assert address not in f"{refused.value} {refused.value.hint}"


@pytest.mark.parametrize("host", ["127.0.0.1", "[::1]", "169.254.169.254", "localhost", "2130706433", "0x7f.1"])
def test_an_address_written_as_a_number_is_judged_too(host: str) -> None:
    with pytest.raises(JobError):
        guarded_git.options(f"https://{host}/team/app")


@pytest.mark.parametrize(
    "url",
    ["http://github.com/a/b", "ssh://git@github.com/a/b", "https://user:secret@github.com/a/b", "https:///a/b",
     "https://github.com.\\@evil.example/a", "https://git.shop.example./a/b", "https://gïthub.com/a/b",
     "https://github.com:99999/a/b"],
)  # fmt: skip
def test_an_address_that_could_be_read_in_two_ways_is_refused(url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    answers(monkeypatch, PUBLIC)
    with pytest.raises(JobError) as refused:
        guarded_git.options(url)
    assert "secret" not in f"{refused.value} {refused.value.hint}"


def test_an_unknown_host_is_said_plainly(monkeypatch: pytest.MonkeyPatch) -> None:
    answers(monkeypatch)
    with pytest.raises(JobError, match="could not be found"):
        guarded_git.options(f"https://{HOST}/team/app")


def test_a_name_that_cannot_be_looked_up_now_is_no_typing_mistake(monkeypatch: pytest.MonkeyPatch) -> None:
    def getaddrinfo(*_: object, **__: object) -> list[object]:
        raise socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")

    monkeypatch.setattr(guarded_git.socket, "getaddrinfo", getaddrinfo)
    with pytest.raises(guarded_git.NotReached, match="could not be reached") as raised:
        guarded_git.options(f"https://{HOST}/team/app")
    assert "internet connection" in raised.value.hint


def test_git_connects_to_the_address_that_was_checked(monkeypatch: pytest.MonkeyPatch) -> None:
    answers(monkeypatch, PUBLIC, "2606:2800:220:1::1")
    given = guarded_git.options(f"https://{HOST}:8443/team/app")
    assert f"http.curloptResolve={HOST}:8443:{PUBLIC},[2606:2800:220:1::1]" in given
    assert "http.followRedirects=false" in given
    assert "protocol.allow=never" in given
    # GitHub sends a renamed repository to its new name, on GitHub
    assert "http.followRedirects=false" not in guarded_git.options("https://github.com/team/app")


def test_a_listed_host_inside_may_be_asked_but_never_the_metadata_service(monkeypatch: pytest.MonkeyPatch) -> None:
    answers(monkeypatch, "10.1.2.3")
    for listed in (HOST, "10.0.0.0/8", f"other.internal, {HOST.upper()}"):
        assert guarded_git.options(f"https://{HOST}/team/app", listed)
    with pytest.raises(JobError):
        guarded_git.options(f"https://{HOST}/team/app", "192.168.0.0/16,other.internal")
    answers(monkeypatch, "169.254.169.254")
    for listed in (HOST, "169.254.0.0/16"):
        with pytest.raises(JobError):
            guarded_git.options(f"https://{HOST}/team/app", listed)


@pytest.fixture
def server(tmp_path: Path) -> Iterator[tuple[int, list[str]]]:
    """An https server on this machine that sends everything on to /inside; and what it was asked."""
    asked: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            asked.append(f"{self.headers['Host']}{self.path}")
            self.send_response(302 if "inside" not in self.path else 404)
            self.send_header("Location", f"https://127.0.0.1:{port}/inside/info/refs?service=git-upload-pack")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_: object) -> None:
            pass

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, HOST)])
    now = datetime.datetime.now(datetime.UTC)
    names = x509.SubjectAlternativeName([x509.DNSName(HOST), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))])
    made = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(now - datetime.timedelta(days=1))
        .not_valid_after(now + datetime.timedelta(days=1)).add_extension(names, False).sign(key, hashes.SHA256())
    )  # fmt: skip
    (tmp_path / "cert.pem").write_bytes(made.public_bytes(serialization.Encoding.PEM))
    (tmp_path / "key.pem").write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    context.load_cert_chain(tmp_path / "cert.pem", tmp_path / "key.pem")
    running = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    running.socket = context.wrap_socket(running.socket, server_side=True)
    port = running.server_address[1]
    threading.Thread(target=running.serve_forever, daemon=True).start()
    yield port, asked
    running.shutdown()
    running.server_close()


def test_a_real_git_asks_the_checked_address_and_follows_nothing(
    server: tuple[int, list[str]], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    port, asked = server
    answers(monkeypatch, "127.0.0.1")  # git itself finds no such host: it can only use what it is given
    for variable in ("http_proxy", "https_proxy", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"):
        monkeypatch.delenv(variable, raising=False)
    monkeypatch.setenv("GIT_SSL_CAINFO", str(tmp_path / "cert.pem"))
    monkeypatch.setenv("GIT_TERMINAL_PROMPT", "0")
    url = f"https://{HOST}:{port}/team/app"
    done = subprocess.run(
        ["git", *guarded_git.options(url, HOST), "ls-remote", "--", url], capture_output=True, text=True, timeout=30
    )
    assert done.returncode != 0
    assert asked == [f"{HOST}:{port}/team/app/info/refs?service=git-upload-pack"], done.stderr
