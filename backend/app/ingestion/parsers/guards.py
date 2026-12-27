"""Input guards: local file checks and safe URL downloading.

URL safety covers:
- only http/https, no embedded credentials, no backslashes in the URL;
- every hop (initial URL + redirects) is validated;
- hostnames are resolved once per hop and every resolved IP must be public
  (SSRF guard), unless ``settings.url_allow_private`` is explicitly enabled;
- the connection is pinned to the validated IP(s), so a second DNS answer
  cannot redirect the request to a private address (DNS rebinding);
- streaming download with a hard byte cap and an absolute deadline covering
  the whole fetch (headers, redirects and body), plus a bounded DNS lookup.
"""

from __future__ import annotations

import ipaddress
import os
import socket
import stat
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final
from urllib.parse import urljoin

import httpcore
import httpx
from httpcore._backends.base import SOCKET_OPTION
from httpcore._backends.sync import SyncBackend

from app.core.config import Settings
from app.core.helpers import FileType, file_name_from_url
from app.ingestion.parsers.errors import (
    BlockedURL,
    FetchError,
    FetchTimeout,
    InputTooLarge,
    InvalidInput,
    InvalidURL,
)
from app.ingestion.parsers.registry import detect_file_type_for_local

IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address
Resolver = Callable[[str, int], list[IPAddress]]

_REDIRECT_STATUSES: Final[frozenset[int]] = frozenset({301, 302, 303, 307, 308})
_DEFAULT_PORTS: Final[dict[str, int]] = {"http": 80, "https": 443}
_USER_AGENT: Final[str] = "PolyRAG-ingest/0.1"


@dataclass(frozen=True)
class FetchedResource:
    """In-memory result of a guarded URL download."""

    data: bytes
    content_type: str | None
    final_url: str
    file_name: str


@dataclass(frozen=True)
class LocalFile:
    """Validated local file content read through a single open descriptor."""

    file_type: FileType
    data: bytes


def read_local_file(path: Path, settings: Settings) -> LocalFile:
    """Validate a local file and read it through one opened descriptor.

    Symlinks are rejected and type/size checks run on the opened descriptor
    (``fstat`` + bounded read), so swapping the file between validation and
    parsing cannot change what gets parsed (Docling parses our private copy).
    """
    if not path.exists():
        raise InvalidInput(f"file not found: {path}")
    if path.is_symlink():
        raise InvalidInput(f"symlinked files are not accepted: {path}")
    if not path.is_file():
        raise InvalidInput(f"not a regular file: {path}")
    file_type = detect_file_type_for_local(path, settings.allowed_extensions)

    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        fd = os.open(path, flags)
    except OSError as exc:
        raise InvalidInput(f"cannot open file {path}: {exc}") from exc
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode):
            raise InvalidInput(f"not a regular file: {path}")
        # Re-check the path entry after opening: on platforms without
        # O_NOFOLLOW, swapping the path for a symlink between the pre-check
        # and open would otherwise go unnoticed.
        try:
            link_info = os.stat(path, follow_symlinks=False)
        except OSError as exc:
            raise InvalidInput(f"cannot stat file {path}: {exc}") from exc
        if stat.S_ISLNK(link_info.st_mode):
            raise InvalidInput(f"symlinked files are not accepted: {path}")
        if (link_info.st_dev, link_info.st_ino) != (info.st_dev, info.st_ino):
            raise InvalidInput(f"file changed while being opened: {path}")
        if info.st_size > settings.max_file_bytes:
            raise InputTooLarge(
                f"file is {info.st_size} bytes; limit is {settings.max_file_bytes} bytes"
            )
        with os.fdopen(fd, "rb") as handle:
            fd = -1  # ownership moved to the file object
            data = handle.read(settings.max_file_bytes + 1)
    finally:
        if fd != -1:
            os.close(fd)
    if len(data) > settings.max_file_bytes:
        raise InputTooLarge(f"file exceeds limit of {settings.max_file_bytes} bytes")
    return LocalFile(file_type=file_type, data=data)


class _PinnedNetworkBackend(SyncBackend):
    """Network backend that connects only to pre-validated IP addresses.

    ``connect_tcp`` receives the URL hostname from httpcore; when a pin is
    set we ignore that hostname and connect to the validated IP instead. TLS
    still verifies the original hostname because httpcore passes it to
    ``start_tls`` separately as ``server_hostname``.
    """

    def __init__(self) -> None:
        self._targets: tuple[str, ...] = ()

    def pin(self, ips: Sequence[IPAddress]) -> None:
        self._targets = tuple(ip.compressed for ip in ips)

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[SOCKET_OPTION] | None = None,
    ) -> httpcore.NetworkStream:
        if not self._targets:
            return super().connect_tcp(
                host,
                port,
                timeout=timeout,
                local_address=local_address,
                socket_options=socket_options,
            )
        last_error: Exception | None = None
        for target in self._targets:
            try:
                return super().connect_tcp(
                    target,
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout) as exc:
                last_error = exc
        raise last_error or httpcore.ConnectError(f"could not connect to any address for {host!r}")


class _PinnedTransport(httpx.HTTPTransport):
    """httpx transport wired to a :class:`_PinnedNetworkBackend`."""

    def __init__(self, backend: _PinnedNetworkBackend) -> None:
        super().__init__(trust_env=False)
        self._pool = httpcore.ConnectionPool(
            ssl_context=httpx.create_ssl_context(trust_env=False),
            network_backend=backend,
        )


def _is_blocked_ip(ip: IPAddress) -> bool:
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return _is_blocked_ip(ip.ipv4_mapped)
    return (
        not ip.is_global
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
    )


def _getaddrinfo(host: str, port: int) -> list[IPAddress]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError, OSError) as exc:
        raise FetchError(f"could not resolve host {host!r}: {exc}") from exc
    ips: list[IPAddress] = []
    for info in infos:
        raw = info[4][0].split("%", 1)[0]  # strip IPv6 zone id
        ip = ipaddress.ip_address(raw)
        if ip not in ips:
            ips.append(ip)
    return ips


def resolve_host_ips(host: str, port: int, *, timeout: float | None = None) -> list[IPAddress]:
    """Resolve a hostname to all of its IPv4/IPv6 addresses, bounded by ``timeout``."""
    if timeout is None:
        return _getaddrinfo(host, port)

    resolved: list[list[IPAddress]] = []
    failed: list[FetchError] = []

    def _worker() -> None:
        try:
            resolved.append(_getaddrinfo(host, port))
        except FetchError as exc:
            failed.append(exc)

    worker = threading.Thread(target=_worker, name="polyrag-dns", daemon=True)
    worker.start()
    worker.join(timeout)
    if worker.is_alive():
        raise FetchTimeout(f"timed out after {timeout}s resolving host {host!r}")
    if failed:
        raise failed[0]
    return resolved[0]


def _parse_url(url: str) -> httpx.URL:
    if not isinstance(url, str) or not url.strip():
        raise InvalidURL("URL is empty")
    if any(ch.isspace() or ord(ch) < 32 for ch in url):
        raise InvalidURL("URL contains whitespace or control characters")
    if "\\" in url:
        raise InvalidURL("URL must not contain backslashes")
    try:
        parsed = httpx.URL(url)
    except httpx.InvalidURL as exc:
        raise InvalidURL(f"malformed URL: {exc}") from exc
    if parsed.scheme not in _DEFAULT_PORTS:
        raise InvalidURL(f"only http/https URLs are supported, got {parsed.scheme!r}")
    if parsed.userinfo:
        raise InvalidURL("URLs with embedded credentials are not allowed")
    if not parsed.host:
        raise InvalidURL("URL has no hostname")
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise InvalidURL(f"invalid port: {parsed.port}")
    return parsed


def _resolve_and_validate(
    url: str,
    settings: Settings,
    *,
    resolver: Resolver | None = None,
    timeout: float | None = None,
) -> tuple[httpx.URL, list[IPAddress] | None]:
    """Validate ``url`` and return it with the IPs that must be pinned.

    Returns ``None`` as the IP list when private addresses are explicitly
    allowed (no pinning needed in that trusted mode). ``timeout`` bounds the
    DNS lookup (defaults to ``settings.url_timeout_seconds``).
    """
    parsed = _parse_url(url)
    if settings.url_allow_private:
        return parsed, None
    host = parsed.host
    port = parsed.port if parsed.port is not None else _DEFAULT_PORTS[parsed.scheme]
    try:
        ips: list[IPAddress] = [ipaddress.ip_address(host)]
    except ValueError:
        if resolver is None:
            dns_timeout = settings.url_timeout_seconds if timeout is None else timeout
            ips = resolve_host_ips(host, port, timeout=dns_timeout)
        else:
            ips = resolver(host, port)
    if not ips:
        raise FetchError(f"host {host!r} resolved to no addresses")
    for ip in ips:
        if _is_blocked_ip(ip):
            raise BlockedURL(f"URL host {host!r} resolves to non-public address {ip}")
    return parsed, ips


def validate_url(url: str, settings: Settings, *, resolver: Resolver | None = None) -> None:
    """Validate scheme/credentials and reject hosts resolving to non-public IPs."""
    _resolve_and_validate(url, settings, resolver=resolver)


def fetch_url(
    url: str,
    settings: Settings,
    *,
    resolver: Resolver | None = None,
) -> FetchedResource:
    """Download ``url`` while applying SSRF, redirect, size and timeout guards."""
    deadline = time.monotonic() + settings.url_timeout_seconds
    backend = _PinnedNetworkBackend()
    transport = _PinnedTransport(backend)
    with httpx.Client(
        transport=transport,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": _USER_AGENT},
    ) as client:
        current = url
        for hop in range(settings.url_max_redirects + 1):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FetchTimeout(
                    f"timed out after {settings.url_timeout_seconds}s fetching {current}"
                )
            parsed, pinned_ips = _resolve_and_validate(
                current, settings, resolver=resolver, timeout=remaining
            )
            backend.pin(pinned_ips or [])
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise FetchTimeout(
                    f"timed out after {settings.url_timeout_seconds}s fetching {current}"
                )
            try:
                with client.stream(
                    "GET", str(parsed), timeout=httpx.Timeout(remaining)
                ) as response:
                    if response.status_code in _REDIRECT_STATUSES:
                        location = response.headers.get("location")
                        if not location:
                            raise FetchError(
                                f"redirect {response.status_code} without Location from {current}"
                            )
                        if hop >= settings.url_max_redirects:
                            raise FetchError(
                                f"too many redirects (limit {settings.url_max_redirects})"
                            )
                        current = urljoin(str(parsed), location)
                        continue
                    if not response.is_success:
                        raise FetchError(
                            f"unexpected HTTP status {response.status_code} for {current}"
                        )
                    content_type = response.headers.get("content-type")
                    buffer = bytearray()
                    for chunk in response.iter_bytes():
                        buffer.extend(chunk)
                        if len(buffer) > settings.url_max_bytes:
                            raise InputTooLarge(
                                f"downloaded body exceeds limit of {settings.url_max_bytes} bytes"
                            )
                        if time.monotonic() > deadline:
                            raise FetchTimeout(
                                f"timed out after {settings.url_timeout_seconds}s "
                                f"fetching {current}"
                            )
                    final_url = str(response.url)
                    return FetchedResource(
                        data=bytes(buffer),
                        content_type=content_type,
                        final_url=final_url,
                        file_name=file_name_from_url(final_url),
                    )
            except httpx.TimeoutException as exc:
                raise FetchTimeout(
                    f"timed out after {settings.url_timeout_seconds}s fetching {current}"
                ) from exc
            except httpx.HTTPError as exc:
                raise FetchError(f"failed to fetch {current}: {exc}") from exc
        raise FetchError(f"too many redirects (limit {settings.url_max_redirects})")
