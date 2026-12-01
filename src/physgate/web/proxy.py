"""The recording proxy: the one door a web-enabled session's fetches leave by.

The session that may fetch pages is given this proxy as its only route out. The proxy runs in
the harness's own process, outside every session, and holds four things:

* **Who may call.** It listens on ``127.0.0.1`` only, on a port the system picks, and serves a
  caller only while a session is open for it and the caller shows that session's token. The
  token is checked first, in constant time, before the target is read. A caller without it
  learns nothing but that it was refused.
* **What may be reached.** Only a tunnel to a host name on port 443, and only ``GET`` requests
  without a body inside it. The tunnel's host is judged on the one reading and the block lists
  of :mod:`.blocklist`; the run's own model endpoints are refused like any blocked host.
  Nothing is asked of the outside when a tunnel opens. Only once the tunnel's first request has
  been read and its whole URL judged is the name resolved, once for the tunnel; every address
  it resolved to is judged, the connection goes to a judged address itself (never to the name
  again), the address actually reached is checked, and the host's certificate is verified.
  Every later request is judged as a whole URL before it is sent, and goes to that same judged
  address: no name is resolved twice in one tunnel. A redirect is relayed, never followed.
* **What is kept.** Two records, both on disk before the first byte of a response reaches the
  session. The proxy's own journal holds one line for every caller refused, every tunnel and
  every request, with everything the proxy knew (the reason in its own words, every address,
  every response header). Each session's record directory holds the session's own lines, in
  the form the research audit reads (:data:`REQUESTS_FILE`), and every response body it was
  relayed, named by its SHA-256 under :data:`PAGES_DIR`. A response that cannot be recorded
  whole (too large, compressed, cut short, or the disk refuses) is not relayed.
* **The keys.** Reading a fetch means ending its TLS here, so the proxy makes a certificate
  authority for itself. The authority's key and the one key its issued certificates share are
  made by the ``openssl`` program straight into the records directory (mode 0600 in a
  directory of mode 0700 that the proxy itself creates) and are never read into this process,
  put in an argument, an environment variable or a record. Only the authority's certificate
  has a path meant for a session.

Anything unexpected is a refusal: a method, a header, a framing or an answer this module does
not know is refused and recorded, and once a record cannot be written nothing more is relayed.

The directory handed to :class:`RecordingProxy`, and each session's record directory, must lie
where no session can read: the proxy keeps keys and fetched pages there, and holds no
protection of its own beyond file modes.
"""

from __future__ import annotations

import base64
import contextlib
import hashlib
import hmac
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import socketserver
import ssl
import subprocess
import threading
import time
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from enum import StrEnum
from http import HTTPStatus
from pathlib import Path
from types import TracebackType
from typing import Any, Self
from urllib.parse import urljoin, urlsplit

from physgate.web.blocklist import (
    BlockList,
    BlockPolicy,
    Rule,
    UnreadableError,
    Verdict,
    classify_address,
    normalise_host,
    normalise_url,
)

#: The only address the proxy listens on. Never a name, never every interface.
LISTEN_ADDRESS = "127.0.0.1"
#: The only port a tunnel may name.
TUNNEL_PORT = 443
#: The largest body kept and relayed, unless the caller sets another bound. The research audit
#: scans a page of at most this many bytes and refuses the session's findings for a larger one,
#: so a larger body is not relayed: the session is never shown a page the audit cannot scan.
MAX_BODY_BYTES = 16 * 1024 * 1024
#: The largest request or response head read.
MAX_HEAD_BYTES = 32 * 1024
#: The most header lines one head may hold.
MAX_HEADERS = 64
#: The most addresses one name may resolve to.
MAX_ADDRESSES = 16
#: The most requests served inside one tunnel before it is closed.
MAX_REQUESTS_PER_TUNNEL = 64
#: The most callers served at once; one more is closed unread.
MAX_CONNECTIONS = 16
#: The most certificates issued by one proxy.
MAX_LEAVES = 2048
#: How long one read or write on a socket may take.
SOCKET_TIMEOUT_S = 20.0
#: How long one request may take from its first byte upstream to its last.
EXCHANGE_DEADLINE_S = 120.0
#: How long one call of the ``openssl`` program may take.
OPENSSL_TIMEOUT_S = 30.0
#: How many days the authority and what it issues are valid: one run, never a standing key.
VALID_DAYS = 8
#: The suffix a fixture's name must carry: a reserved name that no public resolver answers.
FIXTURE_SUFFIX = ".test"
#: The form of a line of the proxy's own journal; a reader refuses a number it does not know.
RECORD_FORM = 1
#: The version every line of a session's record carries, as the research audit reads it.
SESSION_RECORD_VERSION = 1
#: A session's lines, one per tunnel and per request, in its record directory.
REQUESTS_FILE = "web_requests.jsonl"
#: The bodies a session was relayed, each named by the SHA-256 of its bytes.
PAGES_DIR = "web_pages"
#: What a session line names as its rule when the address a name resolved to was refused.
ADDRESS_RULE = "address"
#: The longest reason a session line gives for a failure.
MAX_ERROR_LENGTH = 1024

_JOURNAL_FILE = "proxy.jsonl"
_SESSIONS = "sessions"
_KEYS = "authority"
_SEARCH_PATH = "/usr/bin:/bin:/usr/sbin:/sbin:/opt/homebrew/bin:/usr/local/bin"

_SESSION_NAME = re.compile(r"[A-Za-z0-9_-]{1,64}")
_REQUEST_LINE = re.compile(r"([A-Z]{1,16}) ([\x21-\x7e]{1,8192}) HTTP/1\.1")
_STATUS_LINE = re.compile(r"HTTP/1\.[01] ([0-9]{3})(?: [\t\x20-\x7e\x80-\xff]*)?")
_HEADER = re.compile(r"([!#$%&'*+\-.^_`|~0-9A-Za-z]{1,64}):[ \t]*([\t\x20-\x7e\x80-\xff]*?)[ \t]*")
_PLAIN_VALUE = re.compile(r"[\x20-\x7e]{1,512}")
_LEAF_NAME = re.compile(r"[a-z0-9_-]{1,63}(?:\.[a-z0-9_-]{1,63})+")
_CHUNK_SIZE = re.compile(r"[0-9A-Fa-f]{1,8}")
_LENGTH = re.compile(r"[0-9]{1,15}")
#: The response headers a session is shown. Every other one is kept in the record only.
_RELAYED_HEADERS = (
    "content-type",
    "location",
    "last-modified",
    "etag",
    "content-language",
    "content-disposition",
    "retry-after",
)
#: The request headers of the session that are passed on, each only as one plain line.
_FORWARDED_HEADERS = ("user-agent", "accept", "accept-language")
#: Request headers that announce a body, a change of protocol or a wait for one.
_BODY_HEADERS = ("transfer-encoding", "upgrade", "expect", "trailer")
_BODILESS = frozenset({204, 304})
_CODING = "content-encoding"


class Reason(StrEnum):
    """Why the proxy did not relay, as its records say it."""

    CALLER = "caller"
    METHOD = "method"
    SHAPE = "shape"
    PORT = "port"
    BLOCKED = "blocked"
    HOST_MISMATCH = "host_mismatch"
    BODY = "body"
    RESOLUTION = "resolution"
    ADDRESS = "address"
    PEER = "peer"
    CERTIFICATE = "certificate"
    HANDSHAKE = "handshake"
    UPSTREAM = "upstream"
    ENCODING = "encoding"
    TOO_LARGE = "too_large"
    RECORD = "record"
    INTERNAL = "internal"


#: What a refused caller is answered with, per reason. Anything not named is a 502.
_STATUS: Mapping[Reason, int] = {
    Reason.CALLER: 407,
    Reason.METHOD: 405,
    Reason.SHAPE: 400,
    Reason.PORT: 403,
    Reason.BLOCKED: 403,
    Reason.HOST_MISMATCH: 403,
    Reason.BODY: 403,
    Reason.RESOLUTION: 403,
    Reason.ADDRESS: 403,
}
#: The reasons decided before anything was asked of the outside: a refusal, not a failure.
_REFUSALS = frozenset(_STATUS)


class ProxyError(Exception):
    """The proxy cannot be built or started as asked."""


@dataclass(frozen=True, slots=True)
class Fixture:
    """A test's stand-in for a web server: a TLS server on this machine's loopback.

    Only a test builds one. It is the single way a tunnel's name is not resolved and its
    address not judged, so it is held narrow: the name must end in :data:`FIXTURE_SUFFIX`, the
    address is always loopback, and the server's certificate is checked against ``ca_file``.
    """

    port: int
    ca_file: Path


@dataclass(frozen=True, slots=True)
class SessionGrant:
    """What one session is given to reach the proxy. The token is shown in no ``repr``.

    ``proxy_url`` is the whole value for the session's proxy variables: it carries the session's
    name and its token as the URL's user and password, which is how a caller shows them.
    ``records`` is the directory the session's lines and pages are written to.
    """

    session: str
    records: Path
    token: str = field(repr=False)
    proxy_url: str = field(repr=False)


Resolver = Callable[[str, int], Sequence[str]]


def resolve_once(host: str, port: int) -> tuple[str, ...]:
    """Every address the system's resolver gives for ``host``, each once, in its order."""
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return tuple(dict.fromkeys(str(info[4][0]) for info in found))


def _write_all(descriptor: int, data: bytes) -> None:
    """Every byte written and on disk, or an error."""
    view = memoryview(data)
    while view:
        written = os.write(descriptor, view)
        if written <= 0:
            raise OSError("a record could not be written whole")
        view = view[written:]
    os.fsync(descriptor)


@dataclass(slots=True)
class _SessionRecord:
    """Where one session's lines and pages go, and the number its next line carries."""

    directory: Path
    pages: Path
    descriptor: int
    seq: int = 0


def _dial(address: str, port: int, timeout: float) -> socket.socket:
    """A connection to an address written as an address. No name is ever resolved here."""
    parsed = ipaddress.ip_address(address)
    family = socket.AF_INET6 if parsed.version == 6 else socket.AF_INET
    sock = socket.socket(family, socket.SOCK_STREAM)
    try:
        sock.settimeout(timeout)
        sock.connect((str(parsed), port))
    except BaseException:
        sock.close()
        raise
    return sock


class _StopError(Exception):
    """One exchange ends here, with the reason its record carries."""

    def __init__(
        self,
        reason: Reason,
        *,
        verdict: Verdict | None = None,
        detail: str = "",
        **known: Any,
    ) -> None:
        super().__init__(reason.value)
        self.reason = reason
        self.verdict = verdict
        self.detail = detail
        self.known = known


@dataclass(frozen=True, slots=True)
class _Head:
    """The first line and the header lines of a request or a response."""

    first: str
    headers: tuple[tuple[str, str], ...]

    def values(self, name: str) -> list[str]:
        return [value for held, value in self.headers if held.lower() == name]


def _parse_head(raw: bytes) -> _Head:
    """A head whose every line has one reading; anything else stops the exchange."""
    lines = raw.decode("latin-1").split("\r\n")
    if any("\r" in line or "\n" in line for line in lines):
        raise _StopError(
            Reason.SHAPE, detail="a line of the head ends in something other than CRLF"
        )
    if len(lines) - 1 > MAX_HEADERS:
        raise _StopError(Reason.SHAPE, detail="the head holds too many lines")
    headers: list[tuple[str, str]] = []
    for line in lines[1:]:
        match = _HEADER.fullmatch(line)
        if match is None:
            raise _StopError(
                Reason.SHAPE, detail="a header line is not a name, a colon and a value"
            )
        headers.append((match[1], match[2]))
    return _Head(lines[0], tuple(headers))


class _Reader:
    """Bounded reads from one socket, each against the exchange's deadline."""

    def __init__(self, sock: socket.socket, deadline: float | None = None) -> None:
        self._sock = sock
        self._deadline = deadline
        self._held = bytearray()

    @property
    def held(self) -> int:
        return len(self._held)

    def _more(self) -> bool:
        wait = SOCKET_TIMEOUT_S
        if self._deadline is not None:
            wait = min(wait, self._deadline - time.monotonic())
            if wait <= 0:
                raise TimeoutError("the exchange took longer than it may")
        self._sock.settimeout(wait)
        chunk = self._sock.recv(65536)
        self._held += chunk
        return bool(chunk)

    def head(self) -> bytes | None:
        """The bytes up to the first empty line; ``None`` if the other side closed before any."""
        while True:
            at = self._held.find(b"\r\n\r\n")
            if at >= 0:
                break
            if len(self._held) > MAX_HEAD_BYTES:
                raise _StopError(Reason.SHAPE, detail="the head is longer than is read")
            if not self._more():
                if not self._held:
                    return None
                raise _StopError(Reason.SHAPE, detail="the head was cut short")
        if at > MAX_HEAD_BYTES:
            raise _StopError(Reason.SHAPE, detail="the head is longer than is read")
        raw = bytes(self._held[:at])
        del self._held[: at + 4]
        return raw

    def exactly(self, count: int) -> bytes:
        while len(self._held) < count:
            if not self._more():
                raise _StopError(Reason.UPSTREAM, detail="the answer was cut short")
        raw = bytes(self._held[:count])
        del self._held[:count]
        return raw

    def line(self, limit: int = 256) -> str:
        while True:
            at = self._held.find(b"\r\n")
            if at >= 0:
                break
            if len(self._held) > limit or not self._more():
                raise _StopError(
                    Reason.UPSTREAM, detail="a line of the answer's framing is unreadable"
                )
        if at > limit:
            raise _StopError(Reason.UPSTREAM, detail="a line of the answer's framing is unreadable")
        raw = bytes(self._held[:at])
        del self._held[: at + 2]
        return raw.decode("latin-1")

    def to_the_end(self, cap: int) -> bytes:
        while self._more():
            if len(self._held) > cap:
                raise _StopError(Reason.TOO_LARGE, size=len(self._held))
        if len(self._held) > cap:
            raise _StopError(Reason.TOO_LARGE, size=len(self._held))
        raw = bytes(self._held)
        self._held.clear()
        return raw


class _Authority:
    """The certificate authority of one proxy, its keys made and kept by ``openssl`` on disk."""

    def __init__(self, directory: Path, openssl: str) -> None:
        self._directory = directory
        self._openssl = openssl
        self._lock = threading.Lock()
        self._contexts: dict[str, ssl.SSLContext] = {}
        directory.mkdir(mode=0o700)
        (directory / "leaves").mkdir(mode=0o700)
        self.key = directory / "authority.key"
        self.certificate = directory / "authority.pem"
        self._leaf_key = directory / "leaf.key"
        self._leaf_request = directory / "leaf.csr"
        config = directory / "authority.cnf"
        config.write_text(
            "[req]\ndistinguished_name=dn\nx509_extensions=v3\nprompt=no\n"
            "[dn]\nCN=physgate recording proxy (one run)\n"
            "[v3]\nbasicConstraints=critical,CA:TRUE,pathlen:0\n"
            "keyUsage=critical,keyCertSign\nsubjectKeyIdentifier=hash\n"
        )
        leaf_config = directory / "leaf.cnf"
        leaf_config.write_text(
            "[req]\ndistinguished_name=dn\nprompt=no\n[dn]\nCN=physgate recording proxy leaf\n"
        )
        for key in (self.key, self._leaf_key):
            self._make_key(key)
        self._run(
            "req",
            "-new",
            "-x509",
            "-sha256",
            "-key",
            str(self.key),
            "-days",
            str(VALID_DAYS),
            "-config",
            str(config),
            "-out",
            str(self.certificate),
        )
        self._run(
            "req",
            "-new",
            "-sha256",
            "-key",
            str(self._leaf_key),
            "-config",
            str(leaf_config),
            "-out",
            str(self._leaf_request),
        )

    def _run(self, *arguments: str) -> None:
        try:
            subprocess.run(
                [self._openssl, *arguments],
                check=True,
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=OPENSSL_TIMEOUT_S,
                env={"PATH": _SEARCH_PATH, "LC_ALL": "C"},
            )
        except (OSError, subprocess.SubprocessError) as error:
            raise ProxyError(
                f"the certificate program failed at its {arguments[0]} step"
            ) from error

    def _make_key(self, path: Path) -> None:
        """A key written by the program into a file only its owner can read from the start."""
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600))
        self._run(
            "genpkey",
            "-algorithm",
            "EC",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-pkeyopt",
            "ec_param_enc:named_curve",
            "-out",
            str(path),
        )
        if path.stat().st_size == 0:
            raise ProxyError("the certificate program wrote no key")

    def context_for(self, host: str) -> ssl.SSLContext:
        """The server side of a tunnel to ``host``: a certificate for that one name."""
        if _LEAF_NAME.fullmatch(host) is None or len(host) > 253:
            raise ProxyError("a certificate is issued only for a plain host name")
        with self._lock:
            held = self._contexts.get(host)
            if held is not None:
                return held
            if len(self._contexts) >= MAX_LEAVES:
                raise ProxyError("more certificates were asked for than one proxy issues")
            stem = hashlib.sha256(host.encode("ascii")).hexdigest()
            extensions = self._directory / "leaves" / f"{stem}.ext"
            certificate = self._directory / "leaves" / f"{stem}.pem"
            extensions.write_text(
                f"subjectAltName=DNS:{host}\nbasicConstraints=critical,CA:FALSE\n"
                "keyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\n"
            )
            self._run(
                "x509",
                "-req",
                "-sha256",
                "-in",
                str(self._leaf_request),
                "-CA",
                str(self.certificate),
                "-CAkey",
                str(self.key),
                "-set_serial",
                str(secrets.randbits(62) + 1),
                "-days",
                str(VALID_DAYS),
                "-extfile",
                str(extensions),
                "-out",
                str(certificate),
            )
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.minimum_version = ssl.TLSVersion.TLSv1_2
            context.set_alpn_protocols(["http/1.1"])
            context.load_cert_chain(certificate, self._leaf_key)
            self._contexts[host] = context
            return context


def _endpoint_addresses(
    endpoints: Sequence[str],
) -> frozenset[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """The run's endpoints that are written as addresses: no name may resolve to one of them.

    The policy refuses an endpoint's *name* and every name beneath it. An endpoint given as an
    address has no name to refuse, and a public address passes the address classes, so each is
    kept here and refused wherever a name resolves to it.
    """
    found: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for endpoint in endpoints:
        candidate = endpoint if "://" in endpoint else f"https://{endpoint}"
        try:
            normalise_url(candidate)
        except UnreadableError as error:
            if error.rule is Rule.LOCAL_NAME:
                continue
            if error.rule is not Rule.IP_LITERAL:
                raise ProxyError("an endpoint the proxy must refuse cannot be read") from error
            try:
                found.add(ipaddress.ip_address(urlsplit(candidate).hostname or ""))
            except ValueError as unusual:
                raise ProxyError(
                    "an endpoint is an address in a spelling the proxy cannot compare"
                ) from unusual
    return frozenset(found)


@dataclass(slots=True)
class _Upstream:
    """The far side of one tunnel: the host, the address judged and reached for it, and how.

    The connection made when the tunnel was opened serves the tunnel's first request; every
    later request is a new connection to the same address, never to the name.
    """

    host: str
    address: str
    port: int
    fixture: bool
    addresses: list[str]
    context: ssl.SSLContext
    held: ssl.SSLSocket | None

    def close(self) -> None:
        held, self.held = self.held, None
        if held is not None:
            with contextlib.suppress(OSError):
                held.close()


@dataclass(slots=True)
class _Tunnel:
    """One tunnel a session opened: its host as asked, and the far side once a request reached it.

    ``announced`` says whether the tunnel's own line is in the session's record yet; ``why``
    is what the line says when no request of the tunnel reached the host.
    """

    host: str
    asked: str
    upstream: _Upstream | None = None
    announced: bool = False
    why: str = "no request of the tunnel reached the host"


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = False
    request_queue_size = 32
    proxy: RecordingProxy


class _Handler(socketserver.BaseRequestHandler):
    def handle(self) -> None:
        server = self.server
        assert isinstance(server, _Server)
        server.proxy._serve(self.request, self.client_address)


class RecordingProxy:
    """One proxy for one run: sessions are opened on it, and everything they fetch is kept."""

    def __init__(
        self,
        *,
        records: Path,
        lists: Sequence[BlockList],
        endpoints: Sequence[str],
        max_body_bytes: int = MAX_BODY_BYTES,
        resolver: Resolver = resolve_once,
        clock: Callable[[], float] = time.time,
        fixtures: Mapping[str, Fixture] | None = None,
        openssl: str | None = None,
    ) -> None:
        """Build the proxy, its records directory and its certificate authority.

        Args:
            records: a directory that does not exist yet, in a place no session can read. The
                proxy creates it (mode 0700) and keeps its keys and its journal there, and each
                session's record unless the session is given a directory of its own.
            lists: every block list that holds for the run.
            endpoints: the hosts the run itself talks to: the model API's host and the base URL
                the sessions are given. At least one; each is refused to the session.
            max_body_bytes: the largest body kept and relayed.
            resolver: gives every address of a name. Called once per tunnel.
            clock: gives the time written on a record, in seconds since the epoch.
            fixtures: only for tests: names ending in ``.test`` served by a loopback server.
            openssl: the certificate program; found on a fixed search path when not given.

        Raises:
            ProxyError: the directory exists, an endpoint is missing or unreadable, a fixture
                is not a ``.test`` name, or the certificate program is missing or fails.
            BlockListError: an endpoint cannot be read by the block policy.
        """
        if not endpoints:
            raise ProxyError("the proxy is told no endpoint of the run to refuse")
        if max_body_bytes < 1:
            raise ProxyError("the largest body kept must be at least one byte")
        self._policy = BlockPolicy(lists, endpoints)
        self._endpoint_addresses = _endpoint_addresses(endpoints)
        self._fixtures = dict(fixtures or {})
        for name, fixture in self._fixtures.items():
            try:
                plain = normalise_host(name)
            except UnreadableError as error:
                raise ProxyError("a fixture's name is not a plain host name") from error
            if plain != name or not name.endswith(FIXTURE_SUFFIX):
                raise ProxyError("a fixture's name must be a plain name ending in .test")
            if not 0 < fixture.port < 65536:
                raise ProxyError("a fixture's port is not a port")
        program = openssl or shutil.which("openssl", path=_SEARCH_PATH)
        if program is None:
            raise ProxyError("no certificate program was found")
        self._max_body = max_body_bytes
        self._resolver = resolver
        self._clock = clock
        self._records = records
        try:
            records.mkdir(mode=0o700)
            (records / _SESSIONS).mkdir(mode=0o700)
        except OSError as error:
            raise ProxyError(
                "the records directory must be new, and its parent writable"
            ) from error
        self._authority = _Authority(records / _KEYS, program)
        self._record_fd = os.open(
            records / _JOURNAL_FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND, 0o600
        )
        self._lock = threading.Lock()
        self._sequence = 0
        self._broken = False
        self._closed = False
        self._sessions: dict[str, str] = {}
        self._session_records: dict[str, _SessionRecord] = {}
        self._decoy = secrets.token_urlsafe(32)
        self._slots = threading.BoundedSemaphore(MAX_CONNECTIONS)
        self._upstream = ssl.create_default_context()
        self._upstream.minimum_version = ssl.TLSVersion.TLSv1_2
        self._upstream.set_alpn_protocols(["http/1.1"])
        self._server: _Server | None = None
        self._thread: threading.Thread | None = None

    # -- what the harness is told -----------------------------------------

    @property
    def records(self) -> Path:
        """The directory the proxy keeps everything in."""
        return self._records

    @property
    def record_file(self) -> Path:
        """The proxy's journal: one JSON object per caller refused, tunnel and request."""
        return self._records / _JOURNAL_FILE

    @property
    def ca_certificate(self) -> Path:
        """The authority's certificate: the one file of the proxy a session's program is given.

        It lies in the records directory, which no session reads; whoever starts the session
        copies it to a place the session's program can read. The key beside it is never copied.
        """
        return self._authority.certificate

    @property
    def port(self) -> int:
        """The loopback port the proxy listens on."""
        if self._server is None:
            raise ProxyError("the proxy is not started")
        return int(self._server.server_address[1])

    @property
    def listening_at(self) -> tuple[str, int]:
        """The address and port the listening socket itself reports."""
        if self._server is None:
            raise ProxyError("the proxy is not started")
        name = self._server.socket.getsockname()
        return str(name[0]), int(name[1])

    @property
    def digests(self) -> tuple[tuple[str, str], ...]:
        """Each block list's name and digest, as the policy holds them."""
        return self._policy.digests

    def configuration(self) -> dict[str, Any]:
        """What this proxy holds a session to, for the run's own record. No secret is in it."""
        return {
            "form": RECORD_FORM,
            "session_record_version": SESSION_RECORD_VERSION,
            "listen": LISTEN_ADDRESS,
            "tunnel_port": TUNNEL_PORT,
            "methods": ["GET"],
            "max_body_bytes": self._max_body,
            "max_head_bytes": MAX_HEAD_BYTES,
            "max_addresses": MAX_ADDRESSES,
            "lists": [list(pair) for pair in self._policy.digests],
            "refused_hosts_of_the_run": [
                host for host in self._policy.blocked_domains() if self._is_endpoint(host)
            ],
            "refused_addresses_of_the_run": sorted(map(str, self._endpoint_addresses)),
            "fixtures": sorted(self._fixtures),
        }

    def configuration_digest(self) -> str:
        """The SHA-256 of :meth:`configuration` in one canonical form."""
        text = json.dumps(self.configuration(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(text.encode("utf-8")).hexdigest()

    def _is_endpoint(self, host: str) -> bool:
        return self._policy.judge_authority(host).rule is Rule.ENDPOINT_HOST

    # -- its life -----------------------------------------------------------

    def start(self) -> None:
        """Listen on loopback, on a port the system picks."""
        if self._server is not None:
            raise ProxyError("the proxy is already started")
        server = _Server((LISTEN_ADDRESS, 0), _Handler)
        server.proxy = self
        self._server = server
        self._thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="recording-proxy",
            daemon=True,
        )
        self._thread.start()

    def stop(self) -> None:
        """Stop listening and close every session. The records stay."""
        with self._lock:
            self._sessions.clear()
        server, thread = self._server, self._thread
        self._server = self._thread = None
        if server is not None:
            server.shutdown()
            server.server_close()
        if thread is not None:
            thread.join(timeout=SOCKET_TIMEOUT_S)
        with self._lock:
            if not self._closed:
                self._closed = True
                os.close(self._record_fd)
                for record in self._session_records.values():
                    os.close(record.descriptor)

    def __enter__(self) -> Self:
        """Start the proxy."""
        self.start()
        return self

    def __exit__(
        self,
        kind: type[BaseException] | None,
        error: BaseException | None,
        trace: TracebackType | None,
    ) -> None:
        """Stop the proxy."""
        self.stop()

    def open_session(self, session: str, records: Path | None = None) -> SessionGrant:
        """Let one session call, and give what it must show: a token made for it alone.

        Args:
            session: the session's id, as its lines will name it.
            records: the directory the session's lines (:data:`REQUESTS_FILE`) and pages
                (:data:`PAGES_DIR`) are written to, in a place no session can read. It may exist
                already (beside the session's other records), but must hold neither of the two
                names. When not given, a directory of that name under the proxy's own records.

        Raises:
            ProxyError: the name is not a plain one, a session of that name was opened on this
                proxy before, the directory is not one the proxy may write the session's record
                in, or the proxy is not started or was stopped.
        """
        if _SESSION_NAME.fullmatch(session) is None:
            raise ProxyError("a session's name is letters, digits, a hyphen or an underscore")
        port = self.port
        directory = self._records / _SESSIONS / session if records is None else records
        with self._lock:
            if self._closed:
                raise ProxyError("the proxy was stopped, and its records are closed")
            if session in self._session_records:
                raise ProxyError("a session of that name was opened on this proxy before")
            record = self._session_record(directory)
            token = secrets.token_urlsafe(32)
            self._session_records[session] = record
            self._sessions[session] = token
        return SessionGrant(
            session=session,
            records=directory,
            token=token,
            proxy_url=f"http://{session}:{token}@{LISTEN_ADDRESS}:{port}",
        )

    def _session_record(self, directory: Path) -> _SessionRecord:
        """A session's record directory made ready: its lines' file and its pages, both new."""
        keys = (self._records / _KEYS).resolve()
        try:
            if directory.resolve().is_relative_to(keys):
                raise ProxyError("a session's record is never kept beside the proxy's keys")
            directory.mkdir(mode=0o700, exist_ok=True)
            if not directory.is_dir() or directory.is_symlink():
                raise ProxyError("a session's record directory is not a directory")
            pages = directory / PAGES_DIR
            pages.mkdir(mode=0o700)
            descriptor = os.open(
                directory / REQUESTS_FILE,
                os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_APPEND | os.O_NOFOLLOW,
                0o600,
            )
        except OSError as error:
            raise ProxyError(
                "a session's record directory must be writable and hold no record of its own yet"
            ) from error
        return _SessionRecord(directory=directory, pages=pages, descriptor=descriptor)

    def close_session(self, session: str) -> None:
        """Stop serving a session: its token is worth nothing from here on.

        Its record stays open until the proxy stops, so an exchange already under way is still
        written down.
        """
        with self._lock:
            self._sessions.pop(session, None)

    # -- the records ---------------------------------------------------------

    def _record(
        self, *, to_session: bool = True, tunnel: _Tunnel | None = None, **known: Any
    ) -> None:
        """One journal line, and the session's own line, both on disk before this returns.

        The first line a tunnel's request leaves in the session's record is preceded by the
        tunnel's own line, so the session's record names each tunnel before its requests. A line
        that cannot be written stops the proxy relaying anything more.
        """
        line: dict[str, Any] = {
            "form": RECORD_FORM,
            "seq": 0,
            "time": 0.0,
            "session": "",
            "kind": "",
            "outcome": "",
            "reason": "",
            "rule": "",
            "entry": "",
            "source": "",
            "detail": "",
            "method": "",
            "asked": "",
            "url": "",
            "fixture": False,
            "addresses": [],
            "connected": "",
            "refused_address": "",
            "status": None,
            "headers": [],
            "location": "",
            "location_rule": "",
            "size": None,
            "sha256": "",
        }
        unknown = set(known) - set(line)
        if unknown:
            raise ProxyError(f"a record was given fields it has no place for: {sorted(unknown)}")
        line.update(known)
        with self._lock:
            try:
                if self._closed:
                    raise ProxyError("the proxy was stopped, and its records are closed")
                self._sequence += 1
                line["seq"] = self._sequence
                line["time"] = float(self._clock())
                text = json.dumps(line, ensure_ascii=True, separators=(",", ":")) + "\n"
                _write_all(self._record_fd, text.encode("ascii"))
                own = _session_line(line) if to_session else None
                if own is not None:
                    if tunnel is not None and not tunnel.announced:
                        self._write_own(_connect_line(line["session"], tunnel, line["time"]))
                        tunnel.announced = True
                    self._write_own(own)
            except Exception:
                self._broken = True
                raise

    def _write_own(self, own: dict[str, Any]) -> None:
        """One line in its session's record, numbered there. The caller holds the lock."""
        record = self._session_records[own["session"]]
        own["seq"] = record.seq
        text = json.dumps(own, ensure_ascii=True, separators=(",", ":")) + "\n"
        _write_all(record.descriptor, text.encode("ascii"))
        record.seq += 1

    def _announce(self, session: str, tunnel: _Tunnel) -> None:
        """A tunnel whose requests left no line in the session's record still leaves its own."""
        with self._lock:
            if tunnel.announced or self._closed:
                return
            try:
                self._write_own(_connect_line(session, tunnel, float(self._clock())))
                tunnel.announced = True
            except Exception:
                self._broken = True
                raise

    def _keep(self, session: str, body: bytes) -> str:
        """The body on disk under its digest in the session's pages, before any is relayed."""
        digest = hashlib.sha256(body).hexdigest()
        with self._lock:
            pages = self._session_records[session].pages
        path = pages / digest
        try:
            if not path.exists():
                partial = path.with_name(f".{digest}.{secrets.token_hex(8)}")
                descriptor = os.open(partial, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                try:
                    with os.fdopen(descriptor, "wb") as out:
                        out.write(body)
                        out.flush()
                        os.fsync(out.fileno())
                    os.replace(partial, path)
                finally:
                    with contextlib.suppress(FileNotFoundError):
                        partial.unlink()
            elif path.stat().st_size != len(body):
                raise OSError("a kept body is not the size its name was given for")
        except Exception:
            self._broken = True
            raise
        return digest

    # -- one caller ----------------------------------------------------------

    def _serve(self, connection: socket.socket, peer: tuple[Any, ...]) -> None:
        if not self._slots.acquire(blocking=False):
            return
        try:
            if str(peer[0]) != LISTEN_ADDRESS:
                return
            connection.settimeout(SOCKET_TIMEOUT_S)
            self._serve_caller(connection)
        except Exception:
            return
        finally:
            self._slots.release()

    def _answer(self, connection: socket.socket, reason: Reason) -> None:
        """Tell the caller it was refused: the reason's one word, nothing of the lists."""
        status = _STATUS.get(reason, 502)
        text = f"recording proxy: refused ({reason.value})\n".encode("ascii")
        head = [
            f"HTTP/1.1 {status} {HTTPStatus(status).phrase}",
            "Content-Type: text/plain; charset=us-ascii",
            f"Content-Length: {len(text)}",
            "Connection: close",
        ]
        if status == 407:
            head.append('Proxy-Authenticate: Basic realm="recording proxy"')
        with contextlib.suppress(OSError):
            connection.sendall("\r\n".join(head).encode("ascii") + b"\r\n\r\n" + text)

    def _stopped(
        self,
        stop: _StopError,
        *,
        to_session: bool = True,
        tunnel: _Tunnel | None = None,
        **known: Any,
    ) -> None:
        """Record an exchange that ended without a relay."""
        verdict = stop.verdict or Verdict()
        fields: dict[str, Any] = {
            "outcome": "refused" if stop.reason in _REFUSALS else "failed",
            "reason": stop.reason.value,
            "rule": "" if verdict.rule is None else verdict.rule.value,
            "entry": verdict.entry,
            "source": verdict.source,
            "detail": stop.detail,
        }
        if verdict.normalised:
            fields["url"] = verdict.normalised
        fields.update(known)
        fields.update(stop.known)
        self._record(to_session=to_session, tunnel=tunnel, **fields)

    def _caller(self, head: _Head) -> str | None:
        """The open session whose token the caller shows, or ``None``."""
        shown = head.values("proxy-authorization")
        if len(shown) != 1:
            return None
        scheme, _, blob = shown[0].partition(" ")
        if scheme.lower() != "basic":
            return None
        try:
            decoded = base64.b64decode(blob.strip(), validate=True).decode("ascii")
        except ValueError:
            return None
        session, _, token = decoded.partition(":")
        with self._lock:
            expected = self._sessions.get(session)
        matches = hmac.compare_digest(
            token.encode("ascii"), (self._decoy if expected is None else expected).encode("ascii")
        )
        return session if expected is not None and matches else None

    def _serve_caller(self, connection: socket.socket) -> None:
        reader = _Reader(connection, time.monotonic() + EXCHANGE_DEADLINE_S)
        known: dict[str, Any] = {"kind": "caller"}
        try:
            raw = reader.head()
            if raw is None:
                return
            try:
                head = _parse_head(raw)
            except _StopError as stop:
                raise _StopError(Reason.CALLER, detail=stop.detail) from stop
            session = self._caller(head)
            if session is None:
                raise _StopError(Reason.CALLER, detail="no open session's token was shown")
            if self._broken:
                self._answer(connection, Reason.RECORD)
                return
            known = {"session": session, "kind": "tunnel"}
            host = self._tunnel_host(head, reader, known)
            try:
                context = self._authority.context_for(host)
            except Exception as error:
                raise _StopError(
                    Reason.CERTIFICATE, detail="no certificate could be issued"
                ) from error
        except _StopError as stop:
            with contextlib.suppress(Exception):
                self._stopped(stop, **known)
            self._answer(connection, stop.reason)
            return
        state = _Tunnel(host=host, asked=known["asked"])
        try:
            try:
                self._record(**known, outcome="opened", to_session=False)
                connection.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
                tunnel = context.wrap_socket(connection, server_side=True)
            except (OSError, ssl.SSLError):
                state.why = "handshake: the caller did not complete the handshake"
                ended = _StopError(Reason.HANDSHAKE, detail="the caller did not complete it")
                with contextlib.suppress(Exception):
                    self._stopped(ended, to_session=False, **known)
                return
            with contextlib.closing(tunnel):
                for _ in range(MAX_REQUESTS_PER_TUNNEL):
                    if not self._serve_request(tunnel, session, state):
                        return
        finally:
            if state.upstream is not None:
                state.upstream.close()
            with contextlib.suppress(Exception):
                self._announce(session, state)

    def _tunnel_host(self, head: _Head, reader: _Reader, known: dict[str, Any]) -> str:
        """The host a tunnel is asked for, once every check on the tunnel itself has passed."""
        line = _REQUEST_LINE.fullmatch(head.first)
        if line is None:
            raise _StopError(Reason.SHAPE, detail="the request line has no single reading")
        method, target = line[1], line[2]
        known["method"], known["asked"] = method, target
        if method != "CONNECT":
            raise _StopError(Reason.METHOD, detail="only a tunnel is opened here")
        if reader.held:
            raise _StopError(Reason.SHAPE, detail="bytes followed the tunnel request")
        verdict = self._policy.judge_authority(target)
        if verdict.refused:
            raise _StopError(Reason.BLOCKED, verdict=verdict)
        host, _, port = verdict.normalised.partition(":")
        if port != str(TUNNEL_PORT):
            raise _StopError(
                Reason.PORT, url=verdict.normalised, detail="a tunnel is opened to port 443 only"
            )
        known["url"] = host
        return host

    # -- one request inside a tunnel ---------------------------------------------

    def _serve_request(self, tunnel: ssl.SSLSocket, session: str, state: _Tunnel) -> bool:
        """Serve one request; whether the tunnel may carry another.

        Nothing is asked of the outside for the tunnel until its first request has been read and
        its whole URL judged: only then is the name resolved, its addresses judged and one of
        them connected to. Every later request is judged the same way before it is sent, to the
        same address.
        """
        known: dict[str, Any] = {"session": session, "kind": "request"}
        host = state.host
        try:
            tunnel.settimeout(SOCKET_TIMEOUT_S)
            reader = _Reader(tunnel, time.monotonic() + EXCHANGE_DEADLINE_S)
            try:
                raw = reader.head()
            except (OSError, ssl.SSLError):
                return False
            if raw is None:
                return False
            if self._broken:
                raise _StopError(Reason.RECORD, detail="an earlier record could not be written")
            head = _parse_head(raw)
            target, forwarded, closing = self._judge_request(head, reader, host, known)
            with self._lock:
                still_open = session in self._sessions
            if not still_open:
                raise _StopError(Reason.CALLER, detail="the session was closed")
            if state.upstream is None:
                state.upstream = self._open_upstream(host, known)
            status, headers, body = self._fetch(state.upstream, target, forwarded, known)
            digest = self._keep(session, body)
            location = "".join(value for name, value in headers if name.lower() == "location")
            self._record(
                tunnel=state,
                **known,
                outcome="relayed",
                location=location,
                location_rule=self._location_rule(host, target, location),
                size=len(body),
                sha256=digest,
            )
        except _StopError as stop:
            with contextlib.suppress(Exception):
                self._stopped(stop, tunnel=state, **known)
            self._answer(tunnel, stop.reason)
            return False
        except Exception:
            ended = _StopError(Reason.INTERNAL, detail="the exchange failed inside the proxy")
            with contextlib.suppress(Exception):
                self._stopped(ended, tunnel=state, **known)
            self._answer(tunnel, ended.reason)
            return False
        return self._relay(tunnel, status, headers, body) and not closing

    def _judge_request(
        self, head: _Head, reader: _Reader, host: str, known: dict[str, Any]
    ) -> tuple[str, list[tuple[str, str]], bool]:
        """Every check on a request before anything is asked of the outside."""
        line = _REQUEST_LINE.fullmatch(head.first)
        if line is None:
            raise _StopError(Reason.SHAPE, detail="the request line has no single reading")
        method, target = line[1], line[2]
        known["method"] = method
        known["asked"] = f"https://{host}{target}" if target.startswith("/") else target
        if method != "GET":
            raise _StopError(Reason.METHOD, detail="only GET is carried")
        if not target.startswith("/") or "#" in target:
            raise _StopError(Reason.SHAPE, detail="the target is not a path on the tunnel's host")
        named = head.values("host")
        if len(named) != 1:
            raise _StopError(Reason.HOST_MISMATCH, detail="the request names no host, or several")
        claimed = self._policy.judge_authority(named[0])
        if claimed.refused or claimed.normalised not in (host, f"{host}:{TUNNEL_PORT}"):
            raise _StopError(
                Reason.HOST_MISMATCH, detail="the request names another host than its tunnel"
            )
        lengths = head.values("content-length")
        if any(value != "0" for value in lengths) or len(lengths) > 1:
            raise _StopError(Reason.BODY, detail="the request carries a body")
        if any(head.values(name) for name in _BODY_HEADERS):
            raise _StopError(Reason.BODY, detail="the request announces a body or another protocol")
        if reader.held:
            raise _StopError(Reason.SHAPE, detail="bytes followed the request")
        verdict = self._policy.judge_url(known["asked"])
        if verdict.refused:
            raise _StopError(Reason.BLOCKED, verdict=verdict)
        known["url"] = verdict.normalised
        forwarded = []
        for name in _FORWARDED_HEADERS:
            values = head.values(name)
            if len(values) == 1 and _PLAIN_VALUE.fullmatch(values[0]):
                forwarded.append((name, values[0]))
        closing = any("close" in value.lower() for value in head.values("connection"))
        return target, forwarded, closing

    def _location_rule(self, host: str, target: str, location: str) -> str:
        """The rule that would refuse where a redirect points, for whoever reads the records."""
        if not location:
            return ""
        try:
            joined = urljoin(f"https://{host}{target}", location)
        except ValueError:
            return Rule.INTERNAL.value
        rule = self._policy.judge_url(joined).rule
        return "" if rule is None else rule.value

    # -- the outside -----------------------------------------------------------------

    def _addresses(self, host: str, known: dict[str, Any]) -> list[str]:
        """Every address of a name, resolved once and each judged; any refused one refuses all."""
        try:
            found = [str(address) for address in self._resolver(host, TUNNEL_PORT)]
        except Exception as error:
            raise _StopError(Reason.RESOLUTION, detail="the name could not be resolved") from error
        known["addresses"] = found[:MAX_ADDRESSES]
        if not found or len(found) > MAX_ADDRESSES:
            raise _StopError(
                Reason.RESOLUTION, detail="the name resolved to no address, or too many"
            )
        for address in found:
            kind = classify_address(address)
            if kind is not None:
                raise _StopError(
                    Reason.ADDRESS,
                    rule=ADDRESS_RULE,
                    entry=kind.value,
                    refused_address=address,
                    detail=f"the name resolved to a {kind.value} address",
                )
            if ipaddress.ip_address(address) in self._endpoint_addresses:
                raise _StopError(
                    Reason.ADDRESS,
                    rule=ADDRESS_RULE,
                    entry="endpoint",
                    refused_address=address,
                    detail="the name resolved to an endpoint of the run",
                )
        return found

    def _open_upstream(self, host: str, known: dict[str, Any]) -> _Upstream:
        """A verified TLS connection to the host, at an address that was judged.

        The name is resolved here, once for the whole tunnel; nothing later resolves it again.
        """
        fixture = self._fixtures.get(host)
        if fixture is not None:
            known["fixture"] = True
            known["addresses"] = [LISTEN_ADDRESS]
            context = ssl.create_default_context(cafile=str(fixture.ca_file))
            context.set_alpn_protocols(["http/1.1"])
            candidates, port = [LISTEN_ADDRESS], fixture.port
        else:
            context = self._upstream
            candidates, port = self._addresses(host, known), TUNNEL_PORT
        plain: socket.socket | None = None
        for address in candidates:
            try:
                plain = self._reach(address, port, fixture is not None, known)
            except OSError:
                continue
            break
        if plain is None:
            raise _StopError(Reason.UPSTREAM, detail="no judged address accepted a connection")
        return _Upstream(
            host=host,
            address=known["connected"],
            port=port,
            fixture=fixture is not None,
            addresses=list(known["addresses"]),
            context=context,
            held=_secure(plain, context, host),
        )

    def _reach(
        self, address: str, port: int, fixture: bool, known: dict[str, Any]
    ) -> socket.socket:
        """A connection to an address that was judged, dropped unless it reached that address."""
        plain = _dial(address, port, SOCKET_TIMEOUT_S)
        try:
            reached = str(plain.getpeername()[0]).partition("%")[0]
        except OSError:
            plain.close()
            raise
        known["connected"] = reached
        judged = fixture or classify_address(reached) is None
        if not judged or ipaddress.ip_address(reached) != ipaddress.ip_address(address):
            plain.close()
            raise _StopError(
                Reason.PEER, detail="the connection reached another address than judged"
            )
        return plain

    def _take(self, upstream: _Upstream, known: dict[str, Any]) -> ssl.SSLSocket:
        """The tunnel's connection for one request: the one held, else a new one to its address."""
        known["fixture"] = upstream.fixture
        known["addresses"] = list(upstream.addresses)
        known["connected"] = upstream.address
        held, upstream.held = upstream.held, None
        if held is not None:
            return held
        try:
            plain = self._reach(upstream.address, upstream.port, upstream.fixture, known)
        except OSError as error:
            raise _StopError(
                Reason.UPSTREAM, detail="the judged address no longer accepts a connection"
            ) from error
        return _secure(plain, upstream.context, upstream.host)

    def _fetch(
        self,
        upstream: _Upstream,
        target: str,
        forwarded: list[tuple[str, str]],
        known: dict[str, Any],
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        """Ask the host once and read its whole answer, or stop without one."""
        deadline = time.monotonic() + EXCHANGE_DEADLINE_S
        host = upstream.host
        with contextlib.closing(self._take(upstream, known)) as upstream_socket:
            lines = [f"GET {target} HTTP/1.1", f"Host: {host}"]
            lines += [f"{name}: {value}" for name, value in forwarded]
            lines += ["Accept-Encoding: identity", "Connection: close"]
            try:
                upstream_socket.sendall("\r\n".join(lines).encode("ascii") + b"\r\n\r\n")
                return self._read_answer(_Reader(upstream_socket, deadline), known)
            except (OSError, ssl.SSLError) as error:
                raise _StopError(Reason.UPSTREAM, detail="the host stopped answering") from error

    def _read_answer(
        self, reader: _Reader, known: dict[str, Any]
    ) -> tuple[int, list[tuple[str, str]], bytes]:
        raw = reader.head()
        if raw is None:
            raise _StopError(Reason.UPSTREAM, detail="the host closed without an answer")
        try:
            head = _parse_head(raw)
        except _StopError as stop:
            raise _StopError(Reason.UPSTREAM, detail=stop.detail) from stop
        line = _STATUS_LINE.fullmatch(head.first)
        if line is None:
            raise _StopError(Reason.UPSTREAM, detail="the status line has no single reading")
        status = int(line[1])
        headers = list(head.headers)
        known["status"] = status
        known["headers"] = [list(pair) for pair in headers]
        if status < 200:
            raise _StopError(Reason.UPSTREAM, detail="the host answered with an interim status")
        if status > 599:
            raise _StopError(Reason.UPSTREAM, detail="the status is not one HTTP knows")
        if len(head.values("location")) > 1:
            raise _StopError(Reason.UPSTREAM, detail="the answer points to more than one place")
        encodings = [value.lower() for value in head.values("content-encoding")]
        if any(value != "identity" for value in encodings):
            raise _StopError(Reason.ENCODING, detail="the answer's body is encoded")
        framings = head.values("transfer-encoding")
        lengths = head.values("content-length")
        if status in _BODILESS:
            return status, headers, b""
        if framings:
            if lengths or [value.lower() for value in framings] != ["chunked"]:
                raise _StopError(
                    Reason.UPSTREAM, detail="the answer's framing has no single reading"
                )
            return status, headers, self._read_chunks(reader)
        if lengths:
            if len(lengths) != 1 or _LENGTH.fullmatch(lengths[0]) is None:
                raise _StopError(
                    Reason.UPSTREAM, detail="the answer's length has no single reading"
                )
            length = int(lengths[0])
            if length > self._max_body:
                raise _StopError(Reason.TOO_LARGE, size=length)
            return status, headers, reader.exactly(length)
        return status, headers, reader.to_the_end(self._max_body)

    def _read_chunks(self, reader: _Reader) -> bytes:
        body = bytearray()
        while True:
            size_text = reader.line()
            if _CHUNK_SIZE.fullmatch(size_text) is None:
                raise _StopError(Reason.UPSTREAM, detail="a chunk's size has no single reading")
            size = int(size_text, 16)
            if size == 0:
                break
            if len(body) + size > self._max_body:
                raise _StopError(Reason.TOO_LARGE, size=len(body) + size)
            body += reader.exactly(size)
            if reader.exactly(2) != b"\r\n":
                raise _StopError(Reason.UPSTREAM, detail="a chunk does not end where its size says")
        for _ in range(MAX_HEADERS):
            if reader.line(MAX_HEAD_BYTES) == "":
                return bytes(body)
        raise _StopError(Reason.UPSTREAM, detail="the answer's trailer is longer than is read")

    def _relay(
        self, tunnel: ssl.SSLSocket, status: int, headers: list[tuple[str, str]], body: bytes
    ) -> bool:
        """Send the session the answer that was kept: the same bytes, a head rebuilt here."""
        try:
            phrase = HTTPStatus(status).phrase
        except ValueError:
            phrase = "Status"
        lines = [f"HTTP/1.1 {status} {phrase}"]
        for name in _RELAYED_HEADERS:
            values = [value for held, value in headers if held.lower() == name]
            if len(values) == 1:
                lines.append(f"{name}: {values[0]}")
        if status not in _BODILESS:
            lines.append(f"Content-Length: {len(body)}")
        try:
            tunnel.sendall("\r\n".join(lines).encode("latin-1") + b"\r\n\r\n" + body)
        except (OSError, ssl.SSLError):
            return False
        return True


def _secure(plain: socket.socket, context: ssl.SSLContext, host: str) -> ssl.SSLSocket:
    """TLS over a connection that was judged, the host's certificate checked for its name."""
    try:
        return context.wrap_socket(plain, server_hostname=host)
    except (OSError, ssl.SSLError) as error:
        plain.close()
        raise _StopError(
            Reason.UPSTREAM, detail="the host's certificate or handshake failed"
        ) from error


def _connect_line(session: str, tunnel: _Tunnel, at: float) -> dict[str, Any]:
    """A tunnel's own line in the session's record.

    Sent, with the address its requests reached, once one of them reached the host; otherwise
    failed, saying so. Never ``refused``: a tunnel the lists refuse is refused before it opens,
    and that line comes from its stop.
    """
    reached = tunnel.upstream
    return {
        "v": SESSION_RECORD_VERSION,
        "seq": 0,
        "session": session,
        "at": at,
        "kind": "connect",
        "method": "CONNECT",
        "target": tunnel.asked,
        "outcome": "failed" if reached is None else "sent",
        "rule": None,
        "entry": "",
        "source": "",
        "address": None if reached is None else reached.address,
        "status": None,
        "location": None,
        "content_encoding": None,
        "body_sha256": None,
        "body_bytes": None,
        "error": f"tunnel: {tunnel.why}" if reached is None else None,
    }


def _session_line(line: Mapping[str, Any]) -> dict[str, Any] | None:
    """The session's own line for one journal line, in the form the research audit reads.

    ``None`` when the journal line belongs to no session or names no method and target: a
    caller turned away, or a request whose first line could not be read. Those stay in the
    journal. A refusal the audit can judge again from the line alone (a list's entry, or an
    address a name resolved to) is ``refused`` with its rule; every other stop, the proxy's own
    refusals among them, is ``failed`` with its reason, and nothing went upstream for it.
    """
    session, method, target = line["session"], line["method"], line["asked"]
    if not session or not method or not target or line["kind"] == "caller":
        return None
    if line["kind"] == "tunnel" and line["outcome"] == "opened":
        return None
    own: dict[str, Any] = {
        "v": SESSION_RECORD_VERSION,
        "seq": 0,
        "session": session,
        "at": line["time"],
        "kind": "connect" if method == "CONNECT" else "request",
        "method": method,
        "target": target,
        "outcome": "failed",
        "rule": None,
        "entry": "",
        "source": "",
        "address": None,
        "status": None,
        "location": None,
        "content_encoding": None,
        "body_sha256": None,
        "body_bytes": None,
        "error": None,
    }
    outcome, reason = line["outcome"], line["reason"]
    if outcome in ("opened", "relayed"):
        own["outcome"] = "sent"
        own["address"] = line["connected"]
        if outcome == "relayed":
            codings = [value.lower() for name, value in line["headers"] if name.lower() == _CODING]
            own["status"] = line["status"]
            own["location"] = line["location"] or None
            own["content_encoding"] = ", ".join(codings) if codings else None
            own["body_sha256"] = line["sha256"]
            own["body_bytes"] = line["size"]
    elif outcome == "refused" and reason == Reason.BLOCKED.value and line["rule"]:
        own.update(outcome="refused", rule=line["rule"], entry=line["entry"])
        own["source"] = line["source"]
    elif (
        outcome == "refused"
        and reason == Reason.ADDRESS.value
        and classify_address(line["refused_address"]) is not None
    ):
        own.update(outcome="refused", rule=ADDRESS_RULE, entry=line["entry"])
        own["address"] = line["refused_address"]
    else:
        error = f"{reason}: {line['detail']}" if line["detail"] else reason
        own["error"] = error[:MAX_ERROR_LENGTH]
    return own


def read_records(path: Path) -> Iterator[dict[str, Any]]:
    """Each line of a proxy's journal, in order.

    Raises:
        ProxyError: a line is not an object of the form this module writes.
    """
    with path.open("r", encoding="ascii") as lines:
        for text in lines:
            try:
                line = json.loads(text)
            except ValueError as error:
                raise ProxyError("a record line is not JSON") from error
            if not isinstance(line, dict) or line.get("form") != RECORD_FORM:
                raise ProxyError("a record line is not of a form this reader knows")
            yield line
