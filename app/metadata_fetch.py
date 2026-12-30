from __future__ import annotations

import http.client
import ipaddress
import socket
import ssl
import threading
import time
from concurrent.futures import (
    ThreadPoolExecutor,
    TimeoutError as FutureTimeoutError,
)
from html.parser import HTMLParser
from urllib.parse import urljoin, urlparse


def resolve_short_link_title(
    title: str | None,
    url: str,
    is_url: bool,
    *,
    allow_fetch: bool = True,
) -> str | None:
    if title or not is_url:
        return title
    return short_link_site_title(url, allow_fetch=allow_fetch)

def short_link_site_title(url: str, *, allow_fetch: bool = True) -> str | None:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None

    page_title = _fetch_title_in_threadpool(url, parsed) if allow_fetch else None
    if page_title:
        return page_title[:120]

    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return host[:120] or None

_SHORT_LINK_FETCH_TIMEOUT = 3
_SHORT_LINK_FETCH_MAX_BYTES = 65536
_SHORT_LINK_MAX_REDIRECTS = 3
_SHORT_LINK_REDIRECT_STATUSES = {301, 302, 303, 307, 308}
_SHORT_LINK_ALLOWED_PORTS = {80, 443}
_TITLE_FETCH_MAX_WORKERS = 4
_TITLE_FETCH_SEMAPHORE = threading.BoundedSemaphore(_TITLE_FETCH_MAX_WORKERS)
_TITLE_FETCH_EXECUTOR = ThreadPoolExecutor(
    max_workers=_TITLE_FETCH_MAX_WORKERS,
    thread_name_prefix="rivulet-title-fetch",
)


def _fetch_title_in_threadpool(url: str, parsed_url) -> str | None:
    if not _TITLE_FETCH_SEMAPHORE.acquire(blocking=False):
        return None
    try:
        future = _TITLE_FETCH_EXECUTOR.submit(_run_title_fetch, url, parsed_url)
    except RuntimeError:
        _TITLE_FETCH_SEMAPHORE.release()
        return None
    try:
        return future.result(timeout=_SHORT_LINK_FETCH_TIMEOUT + 0.5)
    except FutureTimeoutError:
        if future.cancel():
            _TITLE_FETCH_SEMAPHORE.release()
        return None
    except Exception:
        return None


def _run_title_fetch(url: str, parsed_url) -> str | None:
    try:
        return _fetch_short_link_page_title(url, parsed_url)
    except Exception:
        return None
    finally:
        _TITLE_FETCH_SEMAPHORE.release()
_BLOCKED_IPV4_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.0.0.0/24",
        "192.0.2.0/24",
        "192.168.0.0/16",
        "198.18.0.0/15",
        "198.51.100.0/24",
        "203.0.113.0/24",
        "224.0.0.0/4",
        "240.0.0.0/4",
    )
)
_BLOCKED_IPV6_NETWORKS = tuple(
    ipaddress.ip_network(cidr)
    for cidr in (
        "::/128",
        "::1/128",
        "::ffff:0:0/96",
        "64:ff9b::/96",
        "64:ff9b:1::/48",
        "100::/64",
        "2001::/32",
        "2001:db8::/32",
        "2002::/16",
        "fc00::/7",
        "fe80::/10",
        "ff00::/8",
    )
)


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host, port, addresses, timeout):
        super().__init__(host, port, timeout=timeout)
        self._pinned_addresses = addresses
        self._pinned_timeout = timeout

    def connect(self):
        self.sock = _connect_pinned_address(self._pinned_addresses, self.port, self._pinned_timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, addresses, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._pinned_addresses = addresses
        self._pinned_timeout = timeout

    def connect(self):
        raw_socket = _connect_pinned_address(self._pinned_addresses, self.port, self._pinned_timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        except Exception:
            raw_socket.close()
            raise


def _connect_pinned_address(addresses, port, timeout):
    last_error = None
    for family, raw_ip in addresses:
        sock = socket.socket(family, socket.SOCK_STREAM)
        sock.settimeout(timeout)
        try:
            if family == socket.AF_INET6:
                sock.connect((raw_ip, port, 0, 0))
            else:
                sock.connect((raw_ip, port))
            return sock
        except OSError as exc:
            last_error = exc
            sock.close()
    raise last_error or OSError("No pinned address available")

def _fetch_short_link_page_title(url: str, parsed_url) -> str | None:
    current_url = url
    parsed = parsed_url
    deadline = time.monotonic() + _SHORT_LINK_FETCH_TIMEOUT
    for _hop in range(_SHORT_LINK_MAX_REDIRECTS + 1):
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            return None
        if parsed.username is not None or parsed.password is not None:
            return None
        target = _resolve_short_link_target(parsed)
        if target is None:
            return None
        hostname, port, addresses = target
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return None
        connection_class = _PinnedHTTPSConnection if parsed.scheme == "https" else _PinnedHTTPConnection
        connection = connection_class(hostname, port, addresses, remaining)
        try:
            request_path = parsed.path or "/"
            if parsed.query:
                request_path = f"{request_path}?{parsed.query}"
            connection.request(
                "GET",
                request_path,
                headers={
                    "User-Agent": "RivuletBin/1.0 (+https://localhost)",
                    "Accept": "text/html,application/xhtml+xml",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            if response.status in _SHORT_LINK_REDIRECT_STATUSES:
                location = response.getheader("Location")
                if not location:
                    return None
                current_url = urljoin(current_url, location.strip())
                parsed = urlparse(current_url)
                continue
            if not 200 <= response.status < 300:
                return None
            content_type = response.headers.get_content_type()
            if content_type not in {"text/html", "application/xhtml+xml"}:
                return None
            charset = response.headers.get_content_charset() or "utf-8"
            raw_body = bytearray()
            sock = getattr(connection, "sock", None)
            while len(raw_body) < _SHORT_LINK_FETCH_MAX_BYTES:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return None
                if sock is not None:
                    sock.settimeout(remaining)
                chunk = response.read1(min(8192, _SHORT_LINK_FETCH_MAX_BYTES - len(raw_body)))
                if not chunk:
                    break
                raw_body.extend(chunk)
            try:
                snippet = raw_body.decode(charset, errors="ignore")
            except LookupError:
                snippet = raw_body.decode("utf-8", errors="ignore")
        except Exception:
            return None
        finally:
            connection.close()
        parser = _HTMLTitleExtractor()
        parser.feed(snippet)
        parser.close()
        return parser.title
    return None

def _resolve_short_link_target(parsed_url):
    if parsed_url.username is not None or parsed_url.password is not None:
        return None
    hostname = parsed_url.hostname
    if not hostname:
        return None
    try:
        explicit_port = parsed_url.port
    except ValueError:
        return None
    default_port = 443 if parsed_url.scheme == "https" else 80
    port = explicit_port or default_port
    if port not in _SHORT_LINK_ALLOWED_PORTS:
        return None
    try:
        resolved = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except OSError:
        return None

    addresses = []
    for entry in resolved:
        family = entry[0]
        if family not in {socket.AF_INET, socket.AF_INET6}:
            continue
        raw_ip = entry[4][0]
        try:
            address = ipaddress.ip_address(raw_ip.split("%", 1)[0])
        except ValueError:
            return None
        if not _is_public_short_link_address(address):
            return None
        addresses.append((family, raw_ip))
    if not addresses:
        return None
    return hostname, port, addresses

def _is_public_short_link_address(address) -> bool:
    if isinstance(address, ipaddress.IPv4Address):
        if any(address in network for network in _BLOCKED_IPV4_NETWORKS):
            return False
    else:
        if address.ipv4_mapped is not None:
            return False
        if any(address in network for network in _BLOCKED_IPV6_NETWORKS):
            return False
    if (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global
    ):
        return False
    return True

class _HTMLTitleExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self._inside_title = False
        self._chunks: list[str] = []

    @property
    def title(self) -> str | None:
        text = " ".join(chunk.strip() for chunk in self._chunks if chunk.strip())
        normalized = " ".join(text.split())
        return normalized or None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "title" and not self._chunks:
            self._inside_title = True

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() == "title":
            self._inside_title = False

    def handle_data(self, data: str) -> None:
        if self._inside_title:
            self._chunks.append(data)


_resolve_short_link_title = resolve_short_link_title
_short_link_site_title = short_link_site_title

__all__ = [
    "_HTMLTitleExtractor",
    "_PinnedHTTPConnection",
    "_PinnedHTTPSConnection",
    "_SHORT_LINK_ALLOWED_PORTS",
    "_SHORT_LINK_FETCH_MAX_BYTES",
    "_SHORT_LINK_FETCH_TIMEOUT",
    "_SHORT_LINK_MAX_REDIRECTS",
    "_TITLE_FETCH_EXECUTOR",
    "_TITLE_FETCH_MAX_WORKERS",
    "_TITLE_FETCH_SEMAPHORE",
    "_connect_pinned_address",
    "_fetch_short_link_page_title",
    "_fetch_title_in_threadpool",
    "_is_public_short_link_address",
    "_resolve_short_link_target",
    "_resolve_short_link_title",
    "_run_title_fetch",
    "_short_link_site_title",
    "resolve_short_link_title",
    "short_link_site_title",
]
