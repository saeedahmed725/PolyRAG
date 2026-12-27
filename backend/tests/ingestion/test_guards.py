from __future__ import annotations

import ipaddress
import socket
import time
from pathlib import Path

import pytest

from app.core.config import Settings
from app.ingestion.parsers import guards
from app.ingestion.parsers.errors import (
    BlockedURL,
    FetchError,
    FetchTimeout,
    InputTooLarge,
    InvalidInput,
    InvalidURL,
    UnsupportedInputType,
)
from app.ingestion.parsers.guards import (
    fetch_url,
    read_local_file,
    resolve_host_ips,
    validate_url,
)


# ---------------------------------------------------------------------------
# Local file guards
# ---------------------------------------------------------------------------
def test_read_local_file_returns_type_and_bytes(
    fixtures_dir: Path, default_settings: Settings
) -> None:
    path = fixtures_dir / "sample.md"
    local = read_local_file(path, default_settings)
    assert local.file_type == "md"
    assert local.data == path.read_bytes()

    empty = read_local_file(fixtures_dir / "zero.md", default_settings)
    assert empty.file_type == "md"
    assert empty.data == b""  # emptiness is handled later by the pipeline


def test_read_local_file_missing_and_directory(tmp_path: Path, default_settings: Settings) -> None:
    with pytest.raises(InvalidInput) as exc_info:
        read_local_file(tmp_path / "missing.md", default_settings)
    assert exc_info.value.code == "invalid_input"

    with pytest.raises(InvalidInput):
        read_local_file(tmp_path, default_settings)


def test_read_local_file_rejects_symlinks(
    fixtures_dir: Path, default_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(Path, "is_symlink", lambda self: True)
    with pytest.raises(InvalidInput) as exc_info:
        read_local_file(fixtures_dir / "sample.md", default_settings)
    assert "symlink" in exc_info.value.message


def test_read_local_file_unsupported_extension(tmp_path: Path, default_settings: Settings) -> None:
    path = tmp_path / "notes.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(UnsupportedInputType):
        read_local_file(path, default_settings)


def test_read_local_file_too_large(tmp_path: Path) -> None:
    path = tmp_path / "big.md"
    path.write_text("0123456789A", encoding="utf-8")  # 11 bytes
    settings = Settings(max_file_bytes=10)
    with pytest.raises(InputTooLarge) as exc_info:
        read_local_file(path, settings)
    assert exc_info.value.code == "input_too_large"


def test_read_local_file_at_limit_is_allowed(tmp_path: Path) -> None:
    path = tmp_path / "exact.md"
    path.write_text("0123456789", encoding="utf-8")  # 10 bytes
    local = read_local_file(path, Settings(max_file_bytes=10))
    assert local.data == b"0123456789"


def test_read_local_file_disallowed_extension_by_settings(fixtures_dir: Path) -> None:
    settings = Settings(allowed_extensions=(".pdf",))
    with pytest.raises(UnsupportedInputType):
        read_local_file(fixtures_dir / "sample.md", settings)


def test_read_local_file_rejects_non_regular_via_fstat(
    fixtures_dir: Path, default_settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate a race where the path was swapped for a non-regular file after
    # the cheap checks: the opened descriptor's fstat must catch it.
    monkeypatch.setattr(guards.stat, "S_ISREG", lambda mode: False)
    with pytest.raises(InvalidInput) as exc_info:
        read_local_file(fixtures_dir / "sample.md", default_settings)
    assert "regular file" in exc_info.value.message


# ---------------------------------------------------------------------------
# URL validation
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "url",
    [
        "",
        "   ",
        "not a url",
        "ftp://example.com/file.pdf",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "http://user:pass@example.com/file.pdf",
        "http://user@example.com/file.pdf",
        "http:///no-host.pdf",
        "http://exa mple.com/file.pdf",
        "http://example.com:99999/file.pdf",
        "http://example.com:0/file.pdf",
        "http://exa\\mple.com/file.pdf",
        "http://example.com\\@evil.com/file.pdf",
    ],
)
def test_validate_url_invalid(url: str, default_settings: Settings) -> None:
    with pytest.raises(InvalidURL) as exc_info:
        validate_url(url, default_settings)
    assert exc_info.value.code == "invalid_url"


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/file.pdf",
        "http://10.1.2.3/file.pdf",
        "http://172.16.0.5/file.pdf",
        "http://192.168.1.10/file.pdf",
        "http://169.254.169.254/latest/meta-data/",
        "http://0.0.0.0/file.pdf",
        "http://[::1]/file.pdf",
        "http://[fc00::1]/file.pdf",
        "http://[fe80::1]/file.pdf",
        "http://[::ffff:127.0.0.1]/file.pdf",
    ],
)
def test_validate_url_blocks_private_addresses(url: str, default_settings: Settings) -> None:
    assert default_settings.url_allow_private is False
    with pytest.raises(BlockedURL) as exc_info:
        validate_url(url, default_settings)
    assert exc_info.value.code == "blocked_url"


def test_validate_url_public_ip_literal_is_allowed(default_settings: Settings) -> None:
    validate_url("https://8.8.8.8/some/file.pdf", default_settings)


def test_validate_url_uses_resolver_and_blocks_if_any_ip_is_private(
    default_settings: Settings,
) -> None:
    public = ipaddress.ip_address("93.184.216.34")
    private = ipaddress.ip_address("10.0.0.7")

    validate_url("https://example.com/a.pdf", default_settings, resolver=lambda h, p: [public])
    with pytest.raises(BlockedURL):
        validate_url("https://example.com/a.pdf", default_settings, resolver=lambda h, p: [private])
    with pytest.raises(BlockedURL):
        validate_url(
            "https://example.com/a.pdf",
            default_settings,
            resolver=lambda h, p: [public, private],
        )


def test_validate_url_resolution_failure_is_fetch_error(default_settings: Settings) -> None:
    def failing_resolver(host: str, port: int):
        raise FetchError("could not resolve host 'nope.invalid'")

    with pytest.raises(FetchError):
        validate_url("https://nope.invalid/a.pdf", default_settings, resolver=failing_resolver)


def test_validate_url_allow_private_flag_skips_ip_blocking() -> None:
    settings = Settings(url_allow_private=True)
    validate_url("http://127.0.0.1:8000/file.pdf", settings)
    validate_url("http://localhost:8000/file.pdf", settings)


def test_validate_url_allow_private_still_rejects_bad_scheme() -> None:
    settings = Settings(url_allow_private=True)
    with pytest.raises(InvalidURL):
        validate_url("ftp://127.0.0.1/file.pdf", settings)


def test_validate_url_passes_default_port_to_resolver(default_settings: Settings) -> None:
    seen: list[tuple[str, int]] = []

    def resolver(host: str, port: int) -> list[ipaddress.IPv4Address]:
        seen.append((host, port))
        return [ipaddress.ip_address("93.184.216.34")]

    validate_url("http://example.com/a.pdf", default_settings, resolver=resolver)
    validate_url("https://example.com/a.pdf", default_settings, resolver=resolver)
    assert seen == [("example.com", 80), ("example.com", 443)]


def test_fetch_url_validates_before_network(default_settings: Settings) -> None:
    with pytest.raises(InvalidURL):
        fetch_url("ftp://127.0.0.1/file.pdf", default_settings)
    with pytest.raises(BlockedURL):
        fetch_url("http://127.0.0.1/file.pdf", default_settings)


# ---------------------------------------------------------------------------
# DNS resolution robustness
# ---------------------------------------------------------------------------
def test_resolve_host_ips_wraps_unicode_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def failing_getaddrinfo(*args, **kwargs):
        raise UnicodeError("label empty or too long")

    monkeypatch.setattr(socket, "getaddrinfo", failing_getaddrinfo)
    with pytest.raises(FetchError) as exc_info:
        resolve_host_ips("a" * 64 + ".com", 80)
    assert exc_info.value.code == "fetch_error"


def test_resolve_host_ips_times_out(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow_getaddrinfo(*args, **kwargs):
        time.sleep(0.5)
        return []

    monkeypatch.setattr(socket, "getaddrinfo", slow_getaddrinfo)
    started = time.monotonic()
    with pytest.raises(FetchTimeout) as exc_info:
        resolve_host_ips("slow.example", 80, timeout=0.05)
    assert exc_info.value.code == "fetch_timeout"
    assert time.monotonic() - started < 0.4


def test_resolve_host_ips_uses_thread_when_timeout_given(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake_info = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
    monkeypatch.setattr(socket, "getaddrinfo", lambda *args, **kwargs: fake_info)
    assert resolve_host_ips("example.com", 80, timeout=1.0) == [
        ipaddress.ip_address("93.184.216.34")
    ]
