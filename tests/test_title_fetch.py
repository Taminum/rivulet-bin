from __future__ import annotations

import ipaddress
import socket
import threading
import time
from urllib.parse import urlparse

import pytest

import app.metadata_fetch as metadata_fetch
from app.config import get_settings
from tests.access_utils import get_paste_row, new_client
from tests.helpers import publish_paste, slug_from_success_redirect


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "172.16.0.1",
        "192.168.1.1",
        "169.254.169.254",
        "100.64.0.1",
        "100.100.100.100",
        "0.0.0.0",
        "224.0.0.1",
        "240.0.0.1",
        "192.0.2.1",
        "198.18.0.1",
        "198.51.100.1",
        "203.0.113.1",
        "::",
        "::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "64:ff9b::7f00:1",
        "2002:7f00:1::",
        "2001::1",
        "2001:db8::1",
        "fc00::1",
        "fe80::1",
        "ff02::1",
    ],
)
def test_private_and_special_addresses_are_blocked(address):
    assert metadata_fetch._is_public_short_link_address(ipaddress.ip_address(address)) is False


@pytest.mark.parametrize(
    "address",
    [
        "8.8.8.8",
        "1.1.1.1",
        "93.184.216.34",
        "2606:2800:220:1:248:1893:25c8:1946",
    ],
)
def test_public_addresses_are_allowed(address):
    assert metadata_fetch._is_public_short_link_address(ipaddress.ip_address(address)) is True


def _addrinfo(*addresses, family=socket.AF_INET):
    entries = []
    for address in addresses:
        sockaddr = (address, 443, 0, 0) if ":" in address else (address, 443)
        entries.append((family, socket.SOCK_STREAM, 6, "", sockaddr))
    return entries


def test_resolve_target_requires_all_resolved_addresses_to_be_public(monkeypatch):
    monkeypatch.setattr(
        metadata_fetch.socket,
        "getaddrinfo",
        lambda host, port, type=None: _addrinfo("93.184.216.34"),
    )
    target = metadata_fetch._resolve_short_link_target(urlparse("https://example.com/page"))
    assert target == ("example.com", 443, [(socket.AF_INET, "93.184.216.34")])

    for blocked in (
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "192.168.1.10",
        "::1",
        "::ffff:127.0.0.1",
    ):
        family = socket.AF_INET6 if ":" in blocked else socket.AF_INET
        monkeypatch.setattr(
            metadata_fetch.socket,
            "getaddrinfo",
            lambda host, port, type=None, blocked=blocked, family=family: _addrinfo(blocked, family=family),
        )
        assert metadata_fetch._resolve_short_link_target(urlparse("https://example.com/page")) is None

    monkeypatch.setattr(
        metadata_fetch.socket,
        "getaddrinfo",
        lambda host, port, type=None: _addrinfo("93.184.216.34", "127.0.0.1"),
    )
    assert metadata_fetch._resolve_short_link_target(urlparse("https://example.com/page")) is None

    monkeypatch.setattr(
        metadata_fetch.socket,
        "getaddrinfo",
        lambda host, port, type=None: _addrinfo("93.184.216.34"),
    )
    assert metadata_fetch._resolve_short_link_target(urlparse("https://example.com:8080/page")) is None
    assert metadata_fetch._resolve_short_link_target(urlparse("http://example.com:80/page")) is not None
    assert metadata_fetch._resolve_short_link_target(urlparse("https://example.com:443/page")) is not None

    def fail_resolve(host, port, type=None):
        raise OSError("dns failure")

    monkeypatch.setattr(metadata_fetch.socket, "getaddrinfo", fail_resolve)
    assert metadata_fetch._resolve_short_link_target(urlparse("https://example.com/page")) is None


class _FakeHeaders:
    def __init__(self, content_type="text/html; charset=utf-8", location=None):
        self._content_type = content_type
        self._location = location

    def get_content_type(self):
        return self._content_type.split(";", 1)[0].strip().lower()

    def get_content_charset(self):
        for part in self._content_type.split(";")[1:]:
            key, _, value = part.strip().partition("=")
            if key.lower() == "charset":
                return value.strip("\"'")
        return None

    def get(self, name, default=None):
        if name.lower() == "location":
            return self._location
        return default


class _FakeResponse:
    def __init__(
        self,
        status=200,
        *,
        location=None,
        content_type="text/html; charset=utf-8",
        body=b"<html><title>Example Title</title></html>",
    ):
        self.status = status
        self.headers = _FakeHeaders(content_type=content_type, location=location)
        self._body = body
        self._offset = 0
        self.read_amounts = []

    def getheader(self, name):
        return self.headers.get(name)

    def read(self, amt=None):
        self.read_amounts.append(amt)
        if amt is None:
            return self._body
        return self._body[:amt]

    def read1(self, amt=-1):
        self.read_amounts.append(amt)
        if amt is None or amt < 0:
            chunk = self._body[self._offset:]
            self._offset = len(self._body)
            return chunk
        chunk = self._body[self._offset:self._offset + amt]
        self._offset += len(chunk)
        return chunk


class _FakeConnection:
    responses = []
    calls = []

    def __init__(self, host, port, addresses, timeout):
        self.host = host
        self.port = port
        self.addresses = addresses
        self.timeout = timeout
        self.path = None

    def request(self, method, path, headers=None):
        assert method == "GET"
        self.path = path

    def getresponse(self):
        type(self).calls.append((self.host, self.port, self.path, self.addresses))
        return type(self).responses.pop(0)

    def close(self):
        pass


def _install_fake_fetch(monkeypatch, responses):
    public_hosts = {"public.example", "other.example"}
    _FakeConnection.responses = list(responses)
    _FakeConnection.calls = []

    def fake_resolve(parsed_url):
        hostname = parsed_url.hostname
        if hostname not in public_hosts:
            return None
        port = parsed_url.port or (443 if parsed_url.scheme == "https" else 80)
        return hostname, port, [(socket.AF_INET, "93.184.216.34")]

    monkeypatch.setattr(metadata_fetch, "_resolve_short_link_target", fake_resolve)
    monkeypatch.setattr(metadata_fetch, "_PinnedHTTPConnection", _FakeConnection)
    monkeypatch.setattr(metadata_fetch, "_PinnedHTTPSConnection", _FakeConnection)
    return _FakeConnection


def test_fetch_follows_public_redirect_and_pins_validated_address(monkeypatch):
    fake = _install_fake_fetch(
        monkeypatch,
        [
            _FakeResponse(302, location="https://other.example/next"),
            _FakeResponse(200, body=b"<html><title>Other Title</title></html>"),
        ],
    )
    result = metadata_fetch._fetch_short_link_page_title(
        "https://public.example/start",
        urlparse("https://public.example/start"),
    )
    assert result == "Other Title"
    assert fake.calls == [
        ("public.example", 443, "/start", [(socket.AF_INET, "93.184.216.34")]),
        ("other.example", 443, "/next", [(socket.AF_INET, "93.184.216.34")]),
    ]


def test_fetch_blocks_redirect_to_metadata_and_non_http_schemes(monkeypatch):
    fake = _install_fake_fetch(
        monkeypatch,
        [_FakeResponse(302, location="http://169.254.169.254/latest/meta-data/")],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        is None
    )
    assert len(fake.calls) == 1

    fake = _install_fake_fetch(
        monkeypatch,
        [_FakeResponse(302, location="file:///etc/passwd")],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        is None
    )
    assert len(fake.calls) == 1


def test_fetch_limits_redirects_content_type_and_body_size(monkeypatch):
    fake = _install_fake_fetch(
        monkeypatch,
        [_FakeResponse(302, location="https://public.example/loop") for _ in range(5)],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        is None
    )
    assert len(fake.calls) == metadata_fetch._SHORT_LINK_MAX_REDIRECTS + 1

    _install_fake_fetch(
        monkeypatch,
        [_FakeResponse(200, content_type="application/json", body=b'{"title":"nope"}')],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        is None
    )

    large_body = b"<title>Big page</title>" + b"a" * 100000
    response = _FakeResponse(200, body=large_body)
    _install_fake_fetch(monkeypatch, [response])
    title = metadata_fetch._fetch_short_link_page_title(
        "https://public.example/start",
        urlparse("https://public.example/start"),
    )
    assert sum(response.read_amounts) == metadata_fetch._SHORT_LINK_FETCH_MAX_BYTES
    assert all(0 < amount <= 8192 for amount in response.read_amounts)
    assert title == "Big page"


def test_fetch_extracts_title_without_closing_tag(monkeypatch):
    _install_fake_fetch(
        monkeypatch,
        [_FakeResponse(200, body=b"<html><title>Unclosed title")],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        == "Unclosed title"
    )


def test_fetch_unknown_charset_falls_back_to_utf8(monkeypatch):
    _install_fake_fetch(
        monkeypatch,
        [
            _FakeResponse(
                200,
                content_type="text/html; charset=x-unknown-charset",
                body="<title>Привет</title>".encode("utf-8"),
            )
        ],
    )
    assert (
        metadata_fetch._fetch_short_link_page_title(
            "https://public.example/start",
            urlparse("https://public.example/start"),
        )
        == "Привет"
    )


def test_title_fetch_runs_in_dedicated_threadpool_and_falls_back_on_failure(monkeypatch):
    seen_threads = []

    def fake_fetch(url, parsed):
        seen_threads.append(threading.current_thread().name)
        return "Fetched title"

    monkeypatch.setattr(metadata_fetch, "_fetch_short_link_page_title", fake_fetch)
    assert metadata_fetch._short_link_site_title("https://example.com/page") == "Fetched title"
    assert any(name.startswith("rivulet-title-fetch") for name in seen_threads)

    def broken_fetch(url, parsed):
        raise RuntimeError("boom")

    monkeypatch.setattr(metadata_fetch, "_fetch_short_link_page_title", broken_fetch)
    assert metadata_fetch._short_link_site_title("https://www.example.com/page") == "example.com"


def test_title_fetch_timeout_falls_back_and_releases_slot(monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def slow_fetch(url, parsed):
        started.set()
        release.wait(3)
        return "Late title"

    monkeypatch.setattr(metadata_fetch, "_fetch_short_link_page_title", slow_fetch)
    monkeypatch.setattr(metadata_fetch, "_SHORT_LINK_FETCH_TIMEOUT", 0.05)
    begin = time.monotonic()
    result = metadata_fetch._short_link_site_title("https://example.com/page")
    elapsed = time.monotonic() - begin
    assert result == "example.com"
    assert elapsed < 1.5
    assert started.wait(1)
    release.set()
    for _ in range(50):
        if metadata_fetch._TITLE_FETCH_SEMAPHORE._value == metadata_fetch._TITLE_FETCH_MAX_WORKERS:
            break
        time.sleep(0.02)
    assert metadata_fetch._TITLE_FETCH_SEMAPHORE._value == metadata_fetch._TITLE_FETCH_MAX_WORKERS


def test_publish_link_uses_fetched_title_and_survives_fetch_failure(monkeypatch):
    monkeypatch.setattr(
        metadata_fetch,
        "_fetch_short_link_page_title",
        lambda url, parsed: "Fetched Title",
    )
    client = new_client()
    response = publish_paste(
        client,
        content="https://example.com/page",
        title="",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.title == "Fetched Title"
    assert row.content == "https://example.com/page"

    def fail_fetch(url, parsed):
        raise RuntimeError("network down")

    monkeypatch.setattr(metadata_fetch, "_fetch_short_link_page_title", fail_fetch)
    client2 = new_client()
    response = publish_paste(
        client2,
        content="https://example.com/other",
        title="",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.title == "example.com"
    assert row.content == "https://example.com/other"


def test_publish_link_respects_disable_flag(monkeypatch):
    monkeypatch.setenv("ENABLE_TITLE_FETCH", "0")
    get_settings.cache_clear()
    called = []
    monkeypatch.setattr(
        metadata_fetch,
        "_fetch_short_link_page_title",
        lambda url, parsed: called.append(url) or "Should not be used",
    )
    client = new_client()
    response = publish_paste(
        client,
        content="https://example.com/page",
        title="",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert called == []
    assert row.title == "example.com"


def test_publish_link_never_connects_to_private_metadata_address(monkeypatch):
    monkeypatch.setattr(
        metadata_fetch.socket,
        "getaddrinfo",
        lambda host, port, type=None: _addrinfo("169.254.169.254"),
    )

    def unexpected_connection(*args, **kwargs):
        raise AssertionError("title fetch must not connect to a blocked address")

    monkeypatch.setattr(metadata_fetch, "_PinnedHTTPConnection", unexpected_connection)
    monkeypatch.setattr(metadata_fetch, "_PinnedHTTPSConnection", unexpected_connection)
    client = new_client()
    response = publish_paste(
        client,
        content="http://169.254.169.254/latest/meta-data/",
        title="",
        mode="link",
        syntax="text",
    )
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.title == "169.254.169.254"
    assert row.is_url is True

def test_publish_link_with_slow_title_fetch_returns_without_waiting_for_network(monkeypatch):
    started = threading.Event()
    release = threading.Event()

    def slow_fetch(url, parsed):
        started.set()
        release.wait(2)
        return "Late title"

    monkeypatch.setattr(metadata_fetch, "_fetch_short_link_page_title", slow_fetch)
    monkeypatch.setattr(metadata_fetch, "_SHORT_LINK_FETCH_TIMEOUT", 0.05)
    client = new_client()
    begin = time.monotonic()
    response = publish_paste(
        client,
        content="https://example.com/slow",
        title="",
        mode="link",
        syntax="text",
    )
    elapsed = time.monotonic() - begin
    slug = slug_from_success_redirect(response)
    row = get_paste_row(slug)
    assert row is not None
    assert row.title == "example.com"
    assert row.content == "https://example.com/slow"
    assert elapsed < 1.5
    assert started.wait(1)
    release.set()
    for _ in range(50):
        if metadata_fetch._TITLE_FETCH_SEMAPHORE._value == metadata_fetch._TITLE_FETCH_MAX_WORKERS:
            break
        time.sleep(0.02)
    assert metadata_fetch._TITLE_FETCH_SEMAPHORE._value == metadata_fetch._TITLE_FETCH_MAX_WORKERS
