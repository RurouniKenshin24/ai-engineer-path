"""Fetching a job post's page: the one request that goes anywhere but the AI provider.

Only a URL the user gave is fetched, on this machine, with no cookies, keys or resume data.
Each redirect is checked like the first URL.
"""

import functools
import http.client
import io
import ipaddress
import socket
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from html.parser import HTMLParser
from urllib.parse import urlsplit

from aep.errors import AEPError

MAX_BYTES = 2_000_000  # of a job page
TOTAL_TIMEOUT_S = 30  # for the whole fetch, redirects included
_MAX_REDIRECTS = 5
_TIMEOUT_S = 15  # the most for each socket operation, less when less of the total is left
_LIMIT_SLACK_S = 0.1  # a socket timeout this close to the total's end is the total's
_CHUNK_BYTES = 65_536
_USER_AGENT = "ai-engineer-path"
_PASTE = "Paste the job text instead."
_HTML_TYPES = ("text/html", "application/xhtml+xml")


def fetch_job_page(
    url: str,
    *,
    opener: Callable | None = None,
    allow_http_hosts: frozenset[str] = frozenset(),
    clock: Callable[[], float] = time.monotonic,
) -> str:
    """The text of the web page at an https URL; AEPError if it can't be had.

    Hosts in allow_http_hosts (loopback, for tests) may use http, are reached without a
    proxy and may be private addresses. The whole fetch, redirects included, has
    TOTAL_TIMEOUT_S by clock: each socket operation's own timeout doesn't stop a server
    that sends a few bytes at a time, so each connection, send and read is given only the
    time that is left (_TimedConnection), and the time is checked between the body's chunks
    and before each redirect too.
    """
    check_url(url, allow_http_hosts)
    deadline = clock() + TOTAL_TIMEOUT_S
    too_slow = AEPError(
        f"Couldn't fetch the job page: it took longer than {TOTAL_TIMEOUT_S} seconds.",
        hint=_PASTE,
    )

    def in_time() -> None:
        if clock() > deadline:
            raise too_slow

    def time_left() -> float:
        left = deadline - clock()
        if left <= 0:
            raise _OutOfTime
        return min(_TIMEOUT_S, left)

    opener = opener or _build_opener(allow_http_hosts, in_time, time_left).open
    request = urllib.request.Request(url, headers={"User-Agent": _USER_AGENT})
    try:
        with opener(request, timeout=_TIMEOUT_S) as response:
            in_time()
            if response.headers.get_content_type() not in _HTML_TYPES:
                raise AEPError("That address isn't a web page.", hint=_PASTE)
            charset = response.headers.get_content_charset() or "utf-8"
            body = _read_body(response, in_time)
    except urllib.error.HTTPError as error:
        error.close()
        if 300 <= error.code < 400:  # urllib refused the redirect: no address, or not a web one
            raise AEPError(
                "The job page redirected to an address that isn't fetched.", hint=_PASTE
            ) from None
        raise AEPError(f"The job page answered {error.code}.", hint=_PASTE) from None
    except (OSError, http.client.HTTPException, ValueError) as error:
        cause = error.reason if isinstance(error, urllib.error.URLError) else error
        if isinstance(cause, _OutOfTime) or (
            isinstance(cause, TimeoutError) and deadline - clock() < _LIMIT_SLACK_S
        ):
            raise too_slow from None
        raise AEPError(f"Couldn't fetch the job page: {_reason(error)}.", hint=_PASTE) from None
    if len(body) > MAX_BYTES:
        raise AEPError(f"The job page is larger than {megabytes(MAX_BYTES)}.", hint=_PASTE)
    try:
        html = body.decode(charset, errors="replace")
    except (LookupError, ValueError):  # a charset Python doesn't know or can't apply
        html = body.decode("utf-8", errors="replace")
    return _page_text(html)


def _read_body(response, in_time: Callable[[], None]) -> bytes:
    """Up to MAX_BYTES + 1 bytes of the body, a chunk at a time, checking the time before
    each. read1 returns what has arrived, where read(n) would wait for all n bytes."""
    read = getattr(response, "read1", response.read)
    chunks: list[bytes] = []
    size = 0
    while size <= MAX_BYTES:
        in_time()
        chunk = read(min(_CHUNK_BYTES, MAX_BYTES + 1 - size))
        if not chunk:
            break
        chunks.append(chunk)
        size += len(chunk)
    return b"".join(chunks)


def megabytes(size: int) -> str:
    """A size limit in bytes, as "2 MB"."""
    return f"{size / 1_000_000:g} MB"


def check_url(url: str, allow_http_hosts: frozenset[str] = frozenset()) -> None:
    """AEPError unless this URL may be fetched: https (or http to a host in
    allow_http_hosts), no user name or password, not LinkedIn, and not an IP address on a
    private network or a localhost name unless it is in allow_http_hosts. Nothing is fetched,
    so prep checks this before it asks to send anything. Another name that resolves to a
    private address isn't caught."""
    invalid = AEPError("That web address can't be read.", hint=_PASTE)
    if not url.isprintable() or " " in url:
        raise invalid
    try:
        parts = urlsplit(url)
        _ = parts.port  # ValueError for a port that isn't a number
        # As the name is looked up: full-width letters and dots become plain ones.
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
    except ValueError:
        raise invalid from None
    if "@" in parts.netloc:
        raise AEPError(
            "A web address with a user name or password isn't fetched.",
            hint="Remove the part before @ from the address, or paste the job text instead.",
        )
    # urllib decodes %xx in the host after these checks would have read it.
    if not host or "%" in parts.netloc:
        raise invalid
    # LinkedIn itself or a name under it (www., uk.), not one that only ends the same way.
    site = host.rstrip(".")
    if site == "linkedin.com" or site.endswith(".linkedin.com"):
        raise AEPError("LinkedIn pages aren't fetched.", hint=_PASTE)
    if parts.scheme != "https" and not (parts.scheme == "http" and host in allow_http_hosts):
        raise AEPError("Only https:// job pages are fetched.", hint=_PASTE)
    if host not in allow_http_hosts and _private_address(host.rstrip(".")):
        raise AEPError("That address is on a private network.", hint=_PASTE)


def _private_address(host: str) -> bool:
    """Whether the host is localhost (or a name under it, which RFC 6761 keeps on this
    machine without asking DNS) or an IP address that isn't public: private, loopback,
    link-local, unique-local, multicast, reserved or unspecified, or any other range that
    isn't globally reachable. An IPv4-mapped IPv6 address is judged by its IPv4 address, and
    127.1, 0x7f.0.0.1 or 2130706433 as the name lookup reads them (inet_aton)."""
    if host == "localhost" or host.endswith(".localhost"):
        return True
    return _private_ip(host)


def _private_ip(host: str) -> bool:
    """Whether the host is an IP address that isn't public (see _private_address)."""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        try:
            address = ipaddress.IPv4Address(socket.inet_aton(host))
        except OSError:
            return False  # a name, not an address
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return (
        address.is_private
        or address.is_loopback
        or address.is_link_local
        or address.is_multicast
        or address.is_reserved
        or address.is_unspecified
        or not address.is_global  # such as 100.64.0.0/10, shared by carriers
    )


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    max_repeats = _MAX_REDIRECTS + 1  # so a loop ends at our count, not urllib's

    def __init__(self, allow_http_hosts: frozenset[str], in_time: Callable[[], None]) -> None:
        self.allow_http_hosts = allow_http_hosts
        self.in_time = in_time

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        followed = getattr(req, "followed", 0) + 1
        try:
            self.in_time()
            if followed > _MAX_REDIRECTS:
                raise AEPError("The job page redirected too many times.", hint=_PASTE)
            check_url(newurl, self.allow_http_hosts)
        except AEPError:
            fp.close()
            raise
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        new.followed = followed
        return new


class _Proxies(urllib.request.ProxyHandler):
    """The environment's proxies, but none for the hosts allowed to use http."""

    def __init__(self, direct_hosts: frozenset[str]) -> None:
        super().__init__()
        self.direct_hosts = direct_hosts

    def proxy_open(self, req, proxy, type):
        if urlsplit(req.full_url).hostname in self.direct_hosts:
            return None
        return super().proxy_open(req, proxy, type)


class _OutOfTime(TimeoutError):
    """The fetch's total time is spent."""


class _TimedConnection:
    """An HTTP connection whose every socket operation gets only the time left of the
    fetch's total (time_left), so a server that sends its status line, headers or chunk
    sizes a byte at a time can't hold the fetch past it. Each address is connected to with
    the time left, and the socket then gets the time left after the connect, which an https
    handshake keeps to as a whole. Not counted: the name lookup, which the system times; and
    a proxy's answer to an https tunnel (CONNECT), whose each read gets the time that was left
    after the connect."""

    def __init__(self, *args, time_left: Callable[[], float], **kwargs) -> None:
        super().__init__(*args, **kwargs)
        self._time_left = time_left
        self._create_connection = self._connect_in_time

    def connect(self) -> None:
        super().connect()
        self.sock = _TimedSocket(self.sock, self._time_left)

    def _connect_in_time(self, address, timeout, source_address=None) -> socket.socket:
        """socket.create_connection, each address tried with the time that is left, and the
        connected socket's timeout set to the time left after it (timeout isn't used)."""
        host, port = address
        error: OSError = OSError(f"no address found for {host}")
        for family, kind, proto, _, where in socket.getaddrinfo(host, port, 0, socket.SOCK_STREAM):
            timeout = self._time_left()
            sock = socket.socket(family, kind, proto)
            try:
                sock.settimeout(timeout)
                if source_address:
                    sock.bind(source_address)
                sock.connect(where)
                sock.settimeout(self._time_left())  # what an https handshake gets
            except OSError as failed:
                sock.close()
                error = failed
            else:
                return sock
        raise error


class _TimedHTTPConnection(_TimedConnection, http.client.HTTPConnection):
    pass


class _TimedHTTPSConnection(_TimedConnection, http.client.HTTPSConnection):
    pass


class _TimedSocket:
    """A connected socket that sets its timeout to the time left before each send, and
    whose file (what http.client reads the answer from) does so before each read."""

    def __init__(self, sock: socket.socket, time_left: Callable[[], float]) -> None:
        self._sock = sock
        self._time_left = time_left

    def sendall(self, data) -> None:
        """Each send gets the time left (an SSL socket's own sendall gives each of its sends
        the whole timeout)."""
        view = memoryview(data).cast("B")
        while view:
            self._sock.settimeout(self._time_left())
            view = view[self._sock.send(view) :]

    def makefile(self, mode: str = "rb", *args, **kwargs) -> io.BufferedReader:
        if mode != "rb":
            raise ValueError(f"unexpected mode {mode!r}")
        return io.BufferedReader(_TimedReader(self._sock, self._time_left))

    def __getattr__(self, name: str):
        return getattr(self._sock, name)


class _TimedReader(io.RawIOBase):
    """A socket's raw file that sets the socket's timeout to the time left before each read."""

    def __init__(self, sock: socket.socket, time_left: Callable[[], float]) -> None:
        super().__init__()
        self._sock = sock
        self._raw = sock.makefile("rb", buffering=0)  # counted as open until it is closed
        self._time_left = time_left

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int | None:
        self._sock.settimeout(self._time_left())
        return self._raw.readinto(buffer)

    def fileno(self) -> int:
        return self._raw.fileno()

    def close(self) -> None:
        if not self.closed:
            self._raw.close()
        super().close()


class _TimedHTTP(urllib.request.HTTPHandler):
    def __init__(self, time_left: Callable[[], float]) -> None:
        super().__init__()
        self.time_left = time_left

    def http_open(self, req):
        return self.do_open(functools.partial(_TimedHTTPConnection, time_left=self.time_left), req)


class _TimedHTTPS(urllib.request.HTTPSHandler):
    def __init__(self, time_left: Callable[[], float]) -> None:
        super().__init__()
        self.time_left = time_left

    def https_open(self, req):
        connection = functools.partial(_TimedHTTPSConnection, time_left=self.time_left)
        return self.do_open(connection, req, context=self._context)


def _build_opener(
    allow_http_hosts: frozenset[str],
    in_time: Callable[[], None],
    time_left: Callable[[], float],
) -> urllib.request.OpenerDirector:
    # build_opener adds no cookie handling, and these handlers replace its http and https ones.
    return urllib.request.build_opener(
        _Proxies(allow_http_hosts),
        _CheckedRedirects(allow_http_hosts, in_time),
        _TimedHTTP(time_left),
        _TimedHTTPS(time_left),
    )


def _reason(error: Exception) -> str:
    """What went wrong, in a few words."""
    if isinstance(error, urllib.error.URLError):
        error = error.reason
    if isinstance(error, TimeoutError):
        return "timed out"
    if isinstance(error, OSError):
        return error.strerror or str(error)
    if isinstance(error, str):
        return error
    return "the request or the reply was malformed"


_SKIPPED = frozenset({"script", "style", "nav", "footer", "header"})
# Tags that end a line of text; others, like <b>, can sit inside a word.
_BLOCKS = frozenset(
    """
    address article aside blockquote body br dd div dl dt fieldset figure form h1 h2 h3 h4 h5 h6
    head hr html li main ol p pre section table td th title tr ul
    """.split()  # noqa: SIM905 - easier to read and edit as words
)


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIPPED:
            self.skipping += 1
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIPPED:
            self.skipping = max(0, self.skipping - 1)
        elif tag in _BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            # A line break inside the source's text is only white space.
            self.parts.append(data.replace("\n", " "))


def _page_text(html: str) -> str:
    """The page's visible text, a line for each block, with white space collapsed."""
    parser = _TextExtractor()
    try:
        parser.feed(html)
        parser.close()
    except AssertionError:  # how html.parser rejects some malformed declarations
        raise AEPError("Couldn't read the job page.", hint=_PASTE) from None
    lines = (" ".join(line.split()) for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line)
