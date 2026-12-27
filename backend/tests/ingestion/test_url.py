from __future__ import annotations

import inspect
import ipaddress
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from helpers import AR_TITLE, HTML_TITLE_ONLY, has_arabic, normalize_markdown_content
from httpcore._backends.sync import SOCKET_OPTION, SyncBackend

from app.core.config import Settings
from app.ingestion.parsers import guards
from app.ingestion.parsers.base import SourceInput
from app.ingestion.parsers.errors import (
    BlockedURL,
    EmptyContent,
    FetchError,
    FetchTimeout,
    InputTooLarge,
    UnsupportedInputType,
)
from app.ingestion.parsers.guards import fetch_url
from app.ingestion.pipeline import load_source, main


class _FixtureHandler(BaseHTTPRequestHandler):
    fixtures_dir: Path = Path(".")

    def log_message(self, format: str, *args) -> None:
        pass

    def log_error(self, format: str, *args) -> None:
        pass

    def _fixture(self, name: str) -> bytes:
        return (self.fixtures_dir / name).read_bytes()

    def _send(
        self,
        status: int,
        body: bytes = b"",
        content_type: str | None = "text/html; charset=utf-8",
        headers: dict[str, str] | None = None,
    ) -> None:
        try:
            self.send_response(status)
            if content_type is not None:
                self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for key, value in (headers or {}).items():
                self.send_header(key, value)
            self.end_headers()
            if body:
                self.wfile.write(body)
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
            pass

    def do_GET(self) -> None:
        path = urlsplit(self.path).path
        port = self.server.server_port

        if path == "/sample.html":
            self._send(200, self._fixture("sample.html"))
        elif path == "/sample.pdf":
            self._send(200, self._fixture("sample.pdf"), "application/pdf")
        elif path == "/redirect":
            self._send(302, headers={"Location": "/sample.html"})
        elif path == "/redirect-two":
            self._send(302, headers={"Location": "/redirect"})
        elif path == "/redirect-private":
            self._send(302, headers={"Location": f"http://127.0.0.1:{port}/sample.html"})
        elif path == "/loop":
            self._send(302, headers={"Location": "/loop"})
        elif path == "/redirect-without-location":
            self._send(302)
        elif path == "/missing":
            self._send(404, b"not found")
        elif path == "/slow":
            time.sleep(1.5)
            self._send(200, b"<html><body>slow</body></html>")
        elif path == "/drip":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", "40")
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b"x")
                    self.wfile.flush()
                    time.sleep(0.15)
            except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError):
                pass
        elif path == "/big":
            self._send(200, b"x" * 5000)
        elif path == "/download":
            # No URL extension, generic Content-Type: only content sniffing can detect a PDF.
            self._send(200, self._fixture("sample.pdf"), "application/octet-stream")
        elif path == "/notes":
            self._send(
                200,
                "# عنوان الملاحظات\n\nPolyRAG notes body".encode(),
                "text/markdown; charset=utf-8",
            )
        elif path == "/empty":
            self._send(200, b"")
        elif path == "/title-only":
            body = (
                "<!DOCTYPE html><html lang='ar'><head><meta charset='utf-8'>"
                f"<title>{HTML_TITLE_ONLY}</title></head>"
                "<body><p>HTML title fallback body marker.</p></body></html>"
            ).encode()
            self._send(200, body)
        elif path == "/heading-and-title":
            body = (
                "<!DOCTYPE html><html lang='ar'><head><meta charset='utf-8'>"
                "<title>HTML title ignored</title></head>"
                f"<body><h1>{AR_TITLE}</h1><p>Body with heading.</p></body></html>"
            ).encode()
            self._send(200, body)
        elif path == "/plain-unknown":
            self._send(200, b"just some unidentifiable bytes", "application/octet-stream")
        else:
            self._send(404, b"not found")


@pytest.fixture(scope="module")
def http_server(fixtures_dir: Path):
    _FixtureHandler.fixtures_dir = fixtures_dir
    server = ThreadingHTTPServer(("127.0.0.1", 0), _FixtureHandler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    try:
        yield SimpleNamespace(
            port=port,
            base_url=f"http://127.0.0.1:{port}",
            localhost_base_url=f"http://localhost:{port}",
        )
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def _url_settings(**overrides) -> Settings:
    base = {
        "url_allow_private": True,
        "url_timeout_seconds": 2.0,
        "url_max_bytes": 1024 * 1024,
        "url_max_redirects": 5,
    }
    base.update(overrides)
    return Settings(**base)


@pytest.fixture
def url_settings() -> Settings:
    return _url_settings()


# ---------------------------------------------------------------------------
# URL loading
# ---------------------------------------------------------------------------
def test_load_url_html(http_server, url_settings: Settings) -> None:
    url = f"{http_server.base_url}/sample.html"
    docs = load_source(SourceInput.from_url(url), url_settings)
    assert len(docs) == 1
    doc = docs[0]
    content = normalize_markdown_content(doc.page_content)
    assert "MARKER_HTML" in content
    assert has_arabic(content)
    assert doc.metadata == {
        "source": url,
        "file_name": "sample.html",
        "file_type": "html",
        "title": AR_TITLE,
    }


def test_load_url_html_title_falls_back_to_title_element(
    http_server, url_settings: Settings
) -> None:
    url = f"{http_server.base_url}/title-only"
    docs = load_source(SourceInput.from_url(url), url_settings)
    assert len(docs) == 1
    doc = docs[0]
    assert doc.metadata == {
        "source": url,
        "file_name": "title-only",
        "file_type": "html",
        "title": HTML_TITLE_ONLY,
    }
    assert "HTML title fallback body marker." in doc.page_content


def test_load_url_html_heading_prefers_heading_over_title_element(
    http_server, url_settings: Settings
) -> None:
    url = f"{http_server.base_url}/heading-and-title"
    docs = load_source(SourceInput.from_url(url), url_settings)
    assert docs[0].metadata["title"] == AR_TITLE
    assert "Body with heading." in docs[0].page_content


def test_load_url_pdf(http_server, url_settings: Settings) -> None:
    url = f"{http_server.base_url}/sample.pdf"
    docs = load_source(SourceInput.from_url(url), url_settings)
    assert len(docs) == 1
    doc = docs[0]
    assert "MARKER_PDF" in normalize_markdown_content(doc.page_content)
    assert doc.metadata["source"] == url
    assert doc.metadata["file_name"] == "sample.pdf"
    assert doc.metadata["file_type"] == "pdf"
    assert "PolyRAG" in (doc.metadata["title"] or "")


def test_url_redirect_keeps_original_source_and_uses_final_file_name(
    http_server, url_settings: Settings
) -> None:
    url = f"{http_server.base_url}/redirect"
    docs = load_source(SourceInput.from_url(url), url_settings)
    doc = docs[0]
    assert "MARKER_HTML" in normalize_markdown_content(doc.page_content)
    assert doc.metadata["source"] == url
    assert doc.metadata["file_name"] == "sample.html"
    assert doc.metadata["file_type"] == "html"


def test_url_redirect_chain_within_limit(http_server) -> None:
    url = f"{http_server.base_url}/redirect-two"
    docs = load_source(SourceInput.from_url(url), _url_settings(url_max_redirects=2))
    assert docs[0].metadata["source"] == url
    assert docs[0].metadata["file_name"] == "sample.html"


def test_url_redirect_chain_exceeding_limit_fails(http_server) -> None:
    url = f"{http_server.base_url}/redirect-two"
    with pytest.raises(FetchError) as exc_info:
        load_source(SourceInput.from_url(url), _url_settings(url_max_redirects=1))
    assert "too many redirects" in exc_info.value.message


def test_url_redirect_loop_fails(http_server) -> None:
    url = f"{http_server.base_url}/loop"
    with pytest.raises(FetchError) as exc_info:
        load_source(SourceInput.from_url(url), _url_settings(url_max_redirects=2))
    assert exc_info.value.code == "fetch_error"


def test_url_redirect_without_location_fails(http_server, url_settings: Settings) -> None:
    url = f"{http_server.base_url}/redirect-without-location"
    with pytest.raises(FetchError):
        load_source(SourceInput.from_url(url), url_settings)


def test_url_disguised_pdf_is_sniffed(http_server, url_settings: Settings) -> None:
    url = f"{http_server.base_url}/download"
    docs = load_source(SourceInput.from_url(url), url_settings)
    doc = docs[0]
    assert "MARKER_PDF" in normalize_markdown_content(doc.page_content)
    assert doc.metadata["source"] == url
    assert doc.metadata["file_name"] == "download.pdf"
    assert doc.metadata["file_type"] == "pdf"


def test_url_markdown_detected_from_content_type(http_server, url_settings: Settings) -> None:
    url = f"{http_server.base_url}/notes"
    docs = load_source(SourceInput.from_url(url), url_settings)
    doc = docs[0]
    assert doc.metadata["source"] == url
    assert doc.metadata["file_name"] == "notes"
    assert doc.metadata["file_type"] == "md"
    assert doc.metadata["title"] == "عنوان الملاحظات"
    assert "PolyRAG notes body" in doc.page_content


def test_url_404_raises_fetch_error(http_server, url_settings: Settings) -> None:
    with pytest.raises(FetchError) as exc_info:
        load_source(SourceInput.from_url(f"{http_server.base_url}/missing"), url_settings)
    assert "404" in exc_info.value.message


def test_url_body_too_large_raises_input_too_large(http_server) -> None:
    url = f"{http_server.base_url}/big"
    with pytest.raises(InputTooLarge):
        load_source(SourceInput.from_url(url), _url_settings(url_max_bytes=100))


def test_url_timeout_raises_fetch_timeout(http_server) -> None:
    url = f"{http_server.base_url}/slow"
    with pytest.raises(FetchTimeout) as exc_info:
        load_source(SourceInput.from_url(url), _url_settings(url_timeout_seconds=0.2))
    assert exc_info.value.code == "fetch_timeout"


def test_url_slow_drip_body_times_out(http_server) -> None:
    url = f"{http_server.base_url}/drip"
    started = time.monotonic()
    with pytest.raises(FetchTimeout) as exc_info:
        load_source(SourceInput.from_url(url), _url_settings(url_timeout_seconds=0.5))
    assert exc_info.value.code == "fetch_timeout"
    assert time.monotonic() - started < 3.0


def test_url_empty_body_raises_empty_content(http_server, url_settings: Settings) -> None:
    with pytest.raises(EmptyContent):
        load_source(SourceInput.from_url(f"{http_server.base_url}/empty"), url_settings)


def test_url_unknown_type_raises_unsupported(http_server, url_settings: Settings) -> None:
    with pytest.raises(UnsupportedInputType):
        load_source(SourceInput.from_url(f"{http_server.base_url}/plain-unknown"), url_settings)


# ---------------------------------------------------------------------------
# SSRF guards over real HTTP
# ---------------------------------------------------------------------------
def test_localhost_url_blocked_by_default(http_server) -> None:
    url = f"{http_server.base_url}/sample.html"
    with pytest.raises(BlockedURL):
        load_source(SourceInput.from_url(url), _url_settings(url_allow_private=False))


def test_redirect_to_private_ip_is_blocked(http_server, monkeypatch) -> None:
    public = ipaddress.ip_address("93.184.216.34")
    monkeypatch.setattr(guards, "resolve_host_ips", lambda host, port, timeout=None: [public])
    real_connect_tcp = SyncBackend.connect_tcp

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: SOCKET_OPTION | None = None,
    ):
        if host == str(public):
            host = "127.0.0.1"  # route the fake public host to the local server
        return real_connect_tcp(
            self,
            host,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    monkeypatch.setattr(SyncBackend, "connect_tcp", connect_tcp)
    url = f"{http_server.localhost_base_url}/redirect-private"
    with pytest.raises(BlockedURL) as exc_info:
        load_source(SourceInput.from_url(url), _url_settings(url_allow_private=False))
    assert exc_info.value.code == "blocked_url"


def test_fetch_url_pins_connection_to_validated_ip(http_server, monkeypatch) -> None:
    public = ipaddress.ip_address("93.184.216.34")
    monkeypatch.setattr(guards, "resolve_host_ips", lambda host, port, timeout=None: [public])
    connect_hosts: list[str] = []
    real_connect_tcp = SyncBackend.connect_tcp

    def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: SOCKET_OPTION | None = None,
    ):
        connect_hosts.append(host)
        if host == str(public):
            host = "127.0.0.1"
        return real_connect_tcp(
            self,
            host,
            port,
            timeout=timeout,
            local_address=local_address,
            socket_options=socket_options,
        )

    monkeypatch.setattr(SyncBackend, "connect_tcp", connect_tcp)
    url = f"http://rebind.test:{http_server.port}/sample.html"
    resource = fetch_url(url, _url_settings(url_allow_private=False))
    assert b"MARKER_HTML" in resource.data
    assert resource.file_name == "sample.html"
    # The TCP connection used the validated IP, not a fresh DNS lookup of the hostname.
    assert connect_hosts == [str(public)]


def test_fetch_url_does_not_accept_an_injected_client() -> None:
    assert "client" not in inspect.signature(fetch_url).parameters


# ---------------------------------------------------------------------------
# CLI over URL
# ---------------------------------------------------------------------------
def test_cli_loads_url_with_allow_private(http_server, capsys) -> None:
    url = f"{http_server.base_url}/sample.html"
    exit_code = main(["load", url, "--json", "--allow-private"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    doc = payload["documents"][0]
    assert doc["metadata"]["source"] == url
    assert doc["metadata"]["file_type"] == "html"
    assert "MARKER_HTML" in normalize_markdown_content(doc["page_content"])


def test_cli_blocks_private_url_without_flag(http_server, capsys) -> None:
    url = f"{http_server.base_url}/sample.html"
    exit_code = main(["load", url, "--json"])
    captured = capsys.readouterr()
    assert exit_code == 1
    assert "[blocked_url]" in captured.err


def test_cli_strips_surrounding_whitespace_from_url(http_server, capsys) -> None:
    url = f"{http_server.base_url}/sample.html"
    exit_code = main(["load", f"  {url}  ", "--json", "--allow-private"])
    captured = capsys.readouterr()
    assert exit_code == 0
    payload = json.loads(captured.out)
    assert payload["documents"][0]["metadata"]["source"] == url
