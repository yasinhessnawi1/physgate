"""What the recording proxy's rows share: a web server on loopback, a caller, a proxy between.

Nothing here leaves the machine. The stand-in web server listens on ``127.0.0.1`` with a
certificate made for the rows; the proxy reaches it only through its fixture table, by a name
ending in ``.test``. A row that needs a name resolved gives the proxy a resolver of its own.
"""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import socket
import ssl
import subprocess
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from physgate.web.blocklist import BlockList, read_block_list
from physgate.web.proxy import (
    PAGES_DIR,
    REQUESTS_FILE,
    Fixture,
    RecordingProxy,
    SessionGrant,
    read_records,
)

#: The name the rows fetch: the stand-in web server, through the proxy's fixture table.
HOST = "fixture.test"
#: A second name the stand-in's certificate holds, for a row that needs two fixture hosts.
SECOND_HOST = "second.test"
#: The session most rows open.
SESSION = "researcher-1"
#: What a run itself talks to: the model's own host, and a gateway named as a base URL.
ENDPOINTS = ("https://api.anthropic.com", "https://gateway.corp.example/anthropic/v1")
#: A list for the rows: a host refused whole, and one owner's paths on the fetched host itself.
ROW_LIST = b"""
version = 1

[[rows]]
kind = "host"
host = "blocked.example"

[[rows]]
kind = "prefix"
host = "fixture.test"
path = "/secret-owner"
"""
#: The page the stand-in serves, large enough to arrive in several reads.
PAGE = b"<html><body>" + b"a datasheet line with its numbers\n" * 4000 + b"</body></html>"
PAGE_SHA256 = hashlib.sha256(PAGE).hexdigest()
#: A public address a name may resolve to in a row; nothing is ever sent to it.
PUBLIC = "93.184.216.34"


def row_list() -> BlockList:
    """The rows' own block list."""
    return read_block_list(ROW_LIST, "rows")


def _openssl(*arguments: str) -> None:
    subprocess.run(["openssl", *arguments], check=True, capture_output=True, timeout=60)


def _server_certificate(root: Path) -> tuple[Path, ssl.SSLContext]:
    """An authority of the rows' own and a certificate from it for the stand-in's name."""
    ca_key, ca_pem = root / "web-ca.key", root / "web-ca.pem"
    key, request, pem = root / "web.key", root / "web.csr", root / "web.pem"
    ca_config, extensions = root / "web-ca.cnf", root / "web.ext"
    ca_config.write_text(
        "[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n[dn]\nCN=the rows' web\n"
        "[v3]\nbasicConstraints=critical,CA:TRUE\nkeyUsage=critical,keyCertSign\n"
        "subjectKeyIdentifier=hash\n"
    )
    extensions.write_text(
        f"subjectAltName=DNS:{HOST},DNS:{SECOND_HOST}\nbasicConstraints=critical,CA:FALSE\n"
        "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
    )
    for path in (ca_key, key):
        _openssl(
            "genpkey", "-algorithm", "EC", "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-pkeyopt",
            "ec_param_enc:named_curve",
            "-out", str(path),
        )  # fmt: skip
    _openssl(
        "req", "-new", "-x509", "-sha256", "-key", str(ca_key), "-days", "2",
        "-config", str(ca_config), "-out", str(ca_pem),
    )  # fmt: skip
    _openssl("req", "-new", "-key", str(key), "-subj", f"/CN={HOST}", "-out", str(request))
    _openssl(
        "x509", "-req", "-sha256", "-in", str(request), "-CA", str(ca_pem), "-CAkey", str(ca_key),
        "-set_serial", "7", "-days", "2", "-extfile", str(extensions), "-out", str(pem),
    )  # fmt: skip
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(pem, key)
    return ca_pem, context


class _Pages(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *arguments: Any) -> None:
        return

    def _note(self) -> str:
        web = self.server
        assert isinstance(web, _Listening)
        with web.lock:
            web.seen.append(
                {
                    "method": self.command,
                    "target": self.path,
                    "headers": {name.lower(): value for name, value in self.headers.items()},
                }
            )
        return self.path.partition("?")[0]

    def _whole(self, status: int, body: bytes, headers: Sequence[tuple[str, str]] = ()) -> None:
        self.send_response(status)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _raw(self, text: bytes) -> None:
        self.wfile.write(text)
        self.wfile.flush()
        self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802 - the server library's name for the method
        path = self._note()
        if path == "/page":
            self._whole(
                200,
                PAGE,
                [
                    ("Content-Type", "text/html; charset=utf-8"),
                    ("Set-Cookie", "visitor=1"),
                    ("X-Served-By", "the stand-in"),
                ],
            )
        elif path == "/redirect-same":
            self._whole(302, b"", [("Location", "/page?from=redirect-same")])
        elif path == "/redirect-away":
            self._whole(302, b"", [("Location", "https://www.blocked.example/answers")])
        elif path == "/chunked":
            parts = [PAGE[:1000], PAGE[1000:5000], PAGE[5000:]]
            framed = b"".join(b"%x\r\n%s\r\n" % (len(part), part) for part in parts)
            self._raw(
                b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + framed + b"0\r\n\r\n"
            )
        elif path == "/until-close":
            self._raw(b"HTTP/1.1 200 OK\r\nContent-Type: text/plain\r\n\r\n" + PAGE)
        elif path == "/compressed":
            self._whole(200, gzip.compress(PAGE), [("Content-Encoding", "gzip")])
        elif path == "/cut-short":
            self._raw(b"HTTP/1.1 200 OK\r\nContent-Length: 5000\r\n\r\n" + PAGE[:100])
        elif path == "/two-lengths":
            self._raw(b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nContent-Length: 2\r\n\r\npage")
        elif path == "/length-and-chunks":
            self._raw(
                b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\nTransfer-Encoding: chunked\r\n\r\n"
                b"4\r\npage\r\n0\r\n\r\n"
            )
        elif path == "/odd-status":
            self._raw(b"HTTP/1.1 799 Odd\r\nContent-Length: 4\r\n\r\npage")
        elif path == "/two-locations":
            self._raw(
                b"HTTP/1.1 302 Found\r\nLocation: /page\r\nLocation: /other\r\n"
                b"Content-Length: 0\r\n\r\n"
            )
        elif path == "/interim":
            self._raw(b"HTTP/1.1 101 Switching Protocols\r\nUpgrade: other\r\n\r\n")
        else:
            self._whole(404, b"no such page\n")

    def do_POST(self) -> None:  # noqa: N802 - the server library's name for the method
        self._note()
        self._whole(200, b"posted\n")

    do_HEAD = do_POST  # noqa: N815 - the server library's name for the method
    do_PUT = do_POST  # noqa: N815 - the server library's name for the method


class _Listening(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, context: ssl.SSLContext) -> None:
        super().__init__(("127.0.0.1", 0), _Pages)
        self.context = context
        self.lock = threading.Lock()
        self.seen: list[dict[str, Any]] = []
        self.connections = 0

    def get_request(self) -> tuple[socket.socket, Any]:
        plain, peer = self.socket.accept()
        with self.lock:
            self.connections += 1
        plain.settimeout(10)
        try:
            return self.context.wrap_socket(plain, server_side=True), peer
        except OSError:
            plain.close()
            raise


@dataclass
class Web:
    """The stand-in web server and what it was asked."""

    server: _Listening
    ca_file: Path

    @property
    def port(self) -> int:
        return int(self.server.server_address[1])

    @property
    def seen(self) -> list[dict[str, Any]]:
        with self.server.lock:
            return list(self.server.seen)

    @property
    def connections(self) -> int:
        """How many connections the stand-in accepted, whatever was sent on them."""
        with self.server.lock:
            return self.server.connections

    def forget(self) -> None:
        with self.server.lock:
            self.server.seen.clear()
            self.server.connections = 0

    def fixtures(self, *names: str) -> dict[str, Fixture]:
        return {name: Fixture(port=self.port, ca_file=self.ca_file) for name in names or (HOST,)}


@contextmanager
def web_server(root: Path) -> Iterator[Web]:
    """The stand-in web server, listening on loopback for as long as the block lasts."""
    ca_file, context = _server_certificate(root)
    server = _Listening(context)
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
    )
    thread.start()
    try:
        yield Web(server=server, ca_file=ca_file)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=10)


@dataclass
class Names:
    """A resolver of the rows' own: it answers from a script and keeps what it was asked."""

    answers: list[Sequence[str] | Exception]
    asked: list[tuple[str, int]] = field(default_factory=list)

    def __call__(self, host: str, port: int) -> Sequence[str]:
        self.asked.append((host, port))
        answer = self.answers[min(len(self.asked), len(self.answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer


def ticking_clock() -> Callable[[], float]:
    """A clock for the records: ``1.5``, ``2.5`` and so on, one tick per line."""
    count = iter(range(1, 1_000_000))
    lock = threading.Lock()

    def clock() -> float:
        with lock:
            return next(count) + 0.5

    return clock


@contextmanager
def running_proxy(
    root: Path,
    web: Web | None = None,
    **given: Any,
) -> Iterator[RecordingProxy]:
    """A started proxy with the rows' list and endpoints, its records in a new directory."""
    settings: dict[str, Any] = {
        "records": root / "records",
        "lists": [row_list()],
        "endpoints": ENDPOINTS,
        "clock": ticking_clock(),
        "resolver": Names([OSError("no row gave this name an address")]),
        "fixtures": {} if web is None else web.fixtures(),
    }
    settings.update(given)
    proxy = RecordingProxy(**settings)
    proxy.start()
    try:
        yield proxy
    finally:
        proxy.stop()


def lines(proxy: RecordingProxy) -> list[dict[str, Any]]:
    """Every line of the proxy's own journal."""
    return list(read_records(proxy.record_file))


def session_directory(proxy: RecordingProxy, session: str = SESSION) -> Path:
    """Where a session opened with no directory of its own has its record."""
    return proxy.records / "sessions" / session


def session_lines(
    proxy: RecordingProxy, session: str = SESSION, *, count: int | None = None
) -> list[dict[str, Any]]:
    """Every line of one session's own record, as the research audit reads it.

    With ``count``, the record must hold exactly that many lines.
    """
    raw = (session_directory(proxy, session) / REQUESTS_FILE).read_bytes()
    found = [json.loads(text) for text in raw.decode("ascii").splitlines()]
    if count is not None:
        assert len(found) == count, f"the record holds {len(found)} lines, not {count}"
    return found


def pages(proxy: RecordingProxy, session: str = SESSION) -> Path:
    """The directory one session's relayed bodies are kept in."""
    return session_directory(proxy, session) / PAGES_DIR


def everything_kept(proxy: RecordingProxy) -> bytes:
    """Every byte of every file under the proxy's records directory."""
    return b"".join(
        path.read_bytes() for path in sorted(proxy.records.rglob("*")) if path.is_file()
    )


@dataclass
class Answer:
    """One HTTP answer as a caller read it."""

    status: int
    headers: dict[str, str]
    body: bytes


def basic(session: str, token: str) -> str:
    """The credentials line a caller shows the proxy."""
    return "Basic " + base64.b64encode(f"{session}:{token}".encode()).decode()


def read_answer(sock: socket.socket) -> Answer:
    """Read one answer: its head, then as many bytes as it says it has."""
    sock.settimeout(20)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(65536)
        if not chunk:
            break
        data += chunk
    head, _, rest = data.partition(b"\r\n\r\n")
    first, *header_lines = head.decode("latin-1").split("\r\n")
    assert first.startswith("HTTP/1.1 "), f"not an answer: {first!r}"
    headers: dict[str, str] = {}
    for header_line in header_lines:
        name, _, value = header_line.partition(":")
        headers[name.strip().lower()] = value.strip()
    status = int(first.split(" ")[1])
    if "content-length" in headers:
        wanted = int(headers["content-length"])
        while len(rest) < wanted:
            chunk = sock.recv(65536)
            if not chunk:
                break
            rest += chunk
    return Answer(status=status, headers=headers, body=rest)


def ask_for_tunnel(
    proxy: RecordingProxy,
    authority: str,
    credentials: str | None,
    *,
    first_line: str | None = None,
    more: Sequence[str] = (),
) -> tuple[Answer, socket.socket]:
    """Ask the proxy for a tunnel as a caller would, and return its answer and the socket."""
    sock = socket.create_connection(("127.0.0.1", proxy.port), timeout=20)
    request = [first_line or f"CONNECT {authority} HTTP/1.1", f"Host: {authority}"]
    if credentials is not None:
        request.append(f"Proxy-Authorization: {credentials}")
    request += list(more)
    sock.sendall("\r\n".join(request).encode("latin-1") + b"\r\n\r\n")
    return read_answer(sock), sock


def tunnel(
    proxy: RecordingProxy, grant: SessionGrant, host: str = HOST, *, trusting: str | None = None
) -> ssl.SSLSocket:
    """An open tunnel to ``host`` through the proxy, trusting only the proxy's own authority."""
    answer, sock = ask_for_tunnel(proxy, f"{host}:443", basic(grant.session, grant.token))
    assert answer.status == 200, f"no tunnel: {answer.status} {answer.body!r}"
    context = ssl.create_default_context(cafile=str(proxy.ca_certificate))
    return context.wrap_socket(sock, server_hostname=trusting or host)


def send(secure: ssl.SSLSocket, request: bytes) -> Answer:
    """Send raw bytes inside a tunnel and read one answer."""
    secure.sendall(request)
    return read_answer(secure)


def get(
    secure: ssl.SSLSocket, target: str, *, host: str = HOST, more: Sequence[str] = ()
) -> Answer:
    """A plain ``GET`` inside a tunnel."""
    request = [f"GET {target} HTTP/1.1", f"Host: {host}", "User-Agent: the rows", *more]
    return send(secure, "\r\n".join(request).encode("latin-1") + b"\r\n\r\n")


def fetch(proxy: RecordingProxy, grant: SessionGrant, target: str, **given: Any) -> Answer:
    """One tunnel, one ``GET``, and the tunnel closed."""
    with tunnel(proxy, grant) as secure:
        return get(secure, target, **given)
