"""Loading a resume and a job post (all people and companies here are invented)."""

import email.message
import io
import os
import select
import socket
import subprocess
import sys
import threading
import time
import urllib.error
from contextlib import suppress
from dataclasses import FrozenInstanceError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fakes import FakeProvider, FakeUI
from prompt_toolkit.application import create_app_session
from prompt_toolkit.input import create_pipe_input
from prompt_toolkit.output import DummyOutput

from aep.ai.base import CapabilityError
from aep.ai.capabilities import Capabilities
from aep.errors import AEPError
from aep.prep import fetch as fetch_module
from aep.prep import ingest
from aep.prep.fetch import MAX_BYTES, check_url, fetch_job_page
from aep.prep.ingest import (
    MAX_FILE_BYTES,
    MAX_SOURCE_CHARS,
    SourceText,
    load_job_post,
    load_resume,
    transcribe_image,
)
from aep.shell.ui import ShellUI
from aep.ui import RichUI

LOCAL = frozenset({"127.0.0.1"})
PASTE = "Paste the job text instead."

PAGE = b"""<!DOCTYPE html><html><head><title>Widget Engineer at Initrode</title>
<style>body { color: hotpink }</style><script>var tracking = "scripted";</script></head>
<body><header>Site header</header><nav><a href="/">Home link</a></nav>
<main><h1>About   the
role</h1><p>Build <b>wid</b>gets &amp; gadgets.</p><ul><li>Python</li><li>SQL</li></ul></main>
<footer>Footer words</footer></body></html>"""


class _Server(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.routes: dict[str, tuple[int, dict[str, str], bytes]] = {}
        self.seen: list[dict[str, str]] = []  # the headers of each request
        self.on_request = lambda: None  # called before each answer

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server_port}{path}"

    def page(self, path: str, body: bytes, content_type: str = "text/html; charset=utf-8"):
        self.routes[path] = (200, {"Content-Type": content_type}, body)
        return self.url(path)

    def redirect(self, path: str, location: str):
        self.routes[path] = (302, {"Location": location}, b"")
        return self.url(path)

    def handle_error(self, request, client_address):
        pass  # the client hangs up on a page that is too large


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        self.server.seen.append(dict(self.headers))
        self.server.on_request()
        status, headers, body = self.server.routes.get(self.path, (404, {}, b"no"))
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.end_headers()
        with suppress(OSError):
            self.wfile.write(body)

    def log_message(self, format, *args):
        pass


@pytest.fixture
def server():
    with _Server() as server:
        thread = threading.Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        yield server
        server.shutdown()
        thread.join()


def fetch(url):
    return fetch_job_page(url, allow_http_hosts=LOCAL)


def never_open(*args, **kwargs):
    raise AssertionError("a request was made")


def refused(url, **kwargs) -> AEPError:
    """The error for a URL that is refused before any request."""
    with pytest.raises(AEPError) as error:
        fetch_job_page(url, opener=never_open, **kwargs)
    return error.value


# --- fetch_job_page


def test_the_page_text_keeps_the_title_and_drops_scripts_and_navigation(server):
    text = fetch(server.page("/job", PAGE))
    assert text.splitlines() == [
        "Widget Engineer at Initrode",
        "About the role",
        "Build widgets & gadgets.",
        "Python",
        "SQL",
    ]


def test_the_request_carries_the_user_agent_and_no_credentials(server):
    fetch(server.page("/job", PAGE))
    [headers] = server.seen
    assert headers["User-Agent"] == "ai-engineer-path"
    assert not {name.lower() for name in headers} & {"cookie", "authorization", "referer"}


def test_a_cookie_set_on_a_redirect_is_not_sent_back(server):
    server.page("/job", PAGE)
    server.routes["/old"] = (302, {"Location": "/job", "Set-Cookie": "id=1"}, b"")
    fetch(server.url("/old"))
    assert len(server.seen) == 2
    assert all("Cookie" not in headers for headers in server.seen)


def test_the_charset_of_the_content_type_is_used(server):
    body = "<p>Café Zürich</p>".encode("latin-1")
    assert fetch(server.page("/a", body, "text/html; charset=latin-1")) == "Café Zürich"


@pytest.mark.parametrize("content_type", ["text/html", "text/html; charset=no-such-thing"])
def test_without_a_usable_charset_the_page_is_read_as_utf_8(server, content_type):
    body = "<p>Café".encode() + b"\xff</p>"
    assert fetch(server.page("/a", body, content_type)) == "Café�"


def test_an_allowed_host_is_reached_without_the_environment_proxy(server, monkeypatch):
    for name in ("no_proxy", "NO_PROXY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")  # nothing listens there
    assert "Initrode" in fetch(server.page("/job", PAGE))


@pytest.mark.parametrize(
    "url",
    [
        "http://jobs.example.invalid/1",
        "file:///etc/hosts",
        "ftp://jobs.example.invalid/1",
        "https:///no-host",
        "https://jobs.example.invalid:port/1",
        "https://jobs.example.invalid/a b",
        "https://link%65din.com/jobs/1",
    ],
)
def test_a_url_that_is_not_plain_https_is_refused(url):
    assert refused(url).hint == PASTE


@pytest.mark.parametrize(
    "url",
    [
        "https://www.linkedin.com/jobs/view/1",
        "https://LinkedIn.com./jobs/view/1",
        "https://ｌｉｎｋｅｄｉｎ.com/jobs/view/1",
    ],
)
def test_linkedin_is_never_fetched(url):
    error = refused(url)
    assert str(error) == "LinkedIn pages aren't fetched."
    assert error.hint == PASTE


@pytest.mark.parametrize(
    "url",
    ["https://notlinkedin.com/jobs/1", "https://linkedin.com.example.invalid/jobs/1"],
)
def test_a_name_that_only_looks_like_linkedin_is_not_refused(url):
    check_url(url)


@pytest.mark.parametrize("userinfo", ["sam:hunter2", "sam", ":hunter2", ""])
def test_a_url_with_a_user_name_or_password_is_refused(userinfo):
    error = refused(f"https://{userinfo}@jobs.example.invalid/1")
    assert "user name or password" in str(error)
    assert "Remove" in error.hint
    assert "hunter2" not in f"{error} {error.hint}"


@pytest.mark.parametrize(
    "host",
    [
        "10.0.0.8",  # private
        "172.16.4.1",
        "192.168.1.20",
        "127.0.0.1",  # loopback
        "127.1",  # loopback, as the name lookup reads it
        "0x7f.0.0.1",
        "2130706433",
        "169.254.169.254",  # link-local: a cloud's metadata service
        "100.64.0.1",  # shared by carriers
        "224.0.0.251",  # multicast
        "240.0.0.1",  # reserved
        "0.0.0.0",  # unspecified
        "10.0.0.8.",  # a trailing dot
        "[::1]",  # loopback
        "[fe80::1]",  # link-local
        "[fd12:3456::1]",  # unique-local
        "[ff02::1]",  # multicast
        "[::]",  # unspecified
        "[::ffff:192.168.1.20]",  # IPv4-mapped
        "[::ffff:7f00:1]",  # IPv4-mapped 127.0.0.1, written in hex
        "localhost",  # this machine by name, without DNS (RFC 6761)
        "localhost.",
        "LOCALHOST",
        "a.localhost",
    ],
)
def test_an_ip_address_on_a_private_network_is_refused(host):
    error = refused(f"https://{host}/jobs/1")
    assert str(error) == "That address is on a private network."
    assert error.hint == PASTE


@pytest.mark.parametrize(
    "url",
    [
        "https://203.0.114.7/jobs/1",
        "https://[2001:4860:4860::8888]/jobs/1",
        "https://[::ffff:8.8.8.8]/jobs/1",
        "https://10.example.invalid/jobs/1",  # a name that starts with a number
        "https://localhost.example/jobs/1",  # a name that only starts with localhost
        "https://xlocalhost/jobs/1",
        "https://jobs.example.invalid/1",
    ],
)
def test_a_public_ip_address_or_a_name_passes_the_check(url):
    """Only the address as written is judged: a name that resolves to a private address
    isn't caught."""
    check_url(url)


def test_a_private_address_among_the_test_hosts_is_still_allowed(server):
    """The tests' loopback server, allowed over http, may be private."""
    assert server.url("/").startswith("http://127.0.0.1:")
    check_url(server.url("/job"), LOCAL)
    with pytest.raises(AEPError, match="private network"):
        check_url(server.url("/job").replace("http:", "https:"))


@pytest.mark.parametrize(
    "location",
    [
        "http://jobs.example.invalid/1",
        "https://www.linkedin.com/jobs/view/1",
        "https://sam:hunter2@jobs.example.invalid/1",
        "ftp://jobs.example.invalid/1",
        "https://169.254.169.254/latest/meta-data/",
        "https://[::1]/admin",
    ],
)
def test_a_redirect_is_checked_like_the_first_url(server, location):
    with pytest.raises(AEPError) as error:
        fetch(server.redirect("/job", location))
    assert str(error.value) == str(refused(location))


def test_five_redirects_are_followed_and_a_sixth_is_not(server):
    for n in range(6):
        server.redirect(f"/{n}", f"/{n + 1}")
    server.page("/6", PAGE)
    assert "Initrode" in fetch(server.url("/1"))
    with pytest.raises(AEPError, match="redirected too many times"):
        fetch(server.url("/0"))


def test_a_redirect_loop_stops(server):
    server.redirect("/loop", "/loop")
    with pytest.raises(AEPError, match="redirected too many times"):
        fetch(server.url("/loop"))
    assert len(server.seen) == 6


def test_a_body_over_the_limit_is_refused(server):
    body = b"<p>" + b"a" * (MAX_BYTES - 2)
    assert len(body) == MAX_BYTES + 1
    with pytest.raises(AEPError, match="larger than 2 MB") as error:
        fetch(server.page("/big", body))
    assert error.value.hint == PASTE
    assert fetch(server.page("/fits", body[:-1])).startswith("aaa")


def test_a_page_that_is_not_html_is_refused(server):
    with pytest.raises(AEPError, match="isn't a web page") as error:
        fetch(server.page("/job.pdf", b"%PDF-1.4", "application/pdf"))
    assert error.value.hint == PASTE


def test_an_error_status_is_reported(server):
    with pytest.raises(AEPError) as error:
        fetch(server.url("/gone"))
    assert str(error.value) == "The job page answered 404."
    assert error.value.hint == PASTE


@pytest.mark.parametrize(
    "location", ["file:///etc/passwd", "data:text/html,<p>x</p>", "gopher://x.invalid/1"]
)
def test_a_redirect_urllib_itself_refuses_says_so(server, location):
    """urllib refuses a redirect to these schemes before the app's own check."""
    with pytest.raises(AEPError) as error:
        fetch(server.redirect("/job", location))
    assert str(error.value) == "The job page redirected to an address that isn't fetched."
    assert error.value.hint == PASTE


def test_a_redirect_with_no_address_says_so(server):
    server.routes["/job"] = (301, {}, b"")
    with pytest.raises(AEPError) as error:
        fetch(server.url("/job"))
    assert str(error.value) == "The job page redirected to an address that isn't fetched."


class FakeClock:
    """A monotonic clock that moves only when told to."""

    def __init__(self, step: float = 0.0) -> None:
        self.now = 0.0
        self.step = step  # added on each reading

    def __call__(self) -> float:
        reading = self.now
        self.now += self.step
        return reading


class DripResponse:
    """A response whose body arrives a byte at a time, each a second after the last."""

    def __init__(self, clock: FakeClock, size: int = 1_000) -> None:
        self.clock = clock
        self.left = size
        self.reads = 0
        self.headers = email.message.Message()
        self.headers["Content-Type"] = "text/html; charset=utf-8"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read1(self, n: int) -> bytes:
        self.reads += 1
        self.clock.now += 1.0
        if not self.left:
            return b""
        self.left -= 1
        return b"a"

    def read(self, n: int = -1) -> bytes:
        raise AssertionError("read(n) waits for all n bytes; the fetch reads with read1")


def test_a_page_that_drips_stops_at_the_total_time_limit():
    assert fetch_module.TOTAL_TIMEOUT_S == 30
    clock = FakeClock()
    response = DripResponse(clock)

    with pytest.raises(AEPError) as error:
        fetch_job_page(
            "https://jobs.example.invalid/1", opener=lambda r, timeout: response, clock=clock
        )

    assert str(error.value) == "Couldn't fetch the job page: it took longer than 30 seconds."
    assert error.value.hint == PASTE
    assert response.reads == 31  # a byte a second: the 31st ends past the limit


def test_a_page_that_drips_within_the_limit_is_read():
    clock = FakeClock()
    response = DripResponse(clock, size=20)

    text = fetch_job_page(
        "https://jobs.example.invalid/1", opener=lambda r, timeout: response, clock=clock
    )

    assert text == "a" * 20
    assert response.reads == 21  # the last read finds the end


def test_the_time_limit_counts_from_before_the_connection():
    """A slow connection, headers or redirects inside the opener use up the same limit."""
    clock = FakeClock()

    def slow_opener(request, timeout):
        assert timeout == 15  # each socket operation keeps its own timeout
        clock.now += 31
        return DripResponse(clock)

    with pytest.raises(AEPError, match="took longer than 30 seconds"):
        fetch_job_page("https://jobs.example.invalid/1", opener=slow_opener, clock=clock)


def test_a_redirect_after_the_time_limit_is_not_followed(server):
    for n in range(3):
        server.redirect(f"/{n}", f"/{n + 1}")
    server.page("/3", PAGE)
    clock = FakeClock()  # 0 at the start; then 12, 24, 36 as each redirect is answered
    server.on_request = lambda: setattr(clock, "now", clock.now + 12)

    with pytest.raises(AEPError, match="took longer than 30 seconds"):
        fetch_job_page(server.url("/0"), allow_http_hosts=LOCAL, clock=clock)
    assert len(server.seen) == 3  # the third redirect isn't followed
    assert "Initrode" in fetch(server.url("/0"))  # on the real clock, it is


class Dripper:
    """A loopback server that answers with a start, then one byte of filler at a time, every
    20 ms, for at most 5 seconds; or, as a TLS server that never shakes hands, nothing."""

    def __init__(self, start: bytes, filler: bytes = b"a") -> None:
        self.start, self.filler = start, filler
        self.stop = threading.Event()
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def url(self, scheme: str = "http") -> str:
        return f"{scheme}://127.0.0.1:{self.listener.getsockname()[1]}/job"

    def _serve(self) -> None:
        self.listener.settimeout(5)
        with suppress(OSError), self.listener.accept()[0] as connection:
            connection.recv(65_536)  # the request, or a TLS hello
            connection.sendall(self.start)
            for _ in range(250):
                if self.stop.wait(0.02):
                    break
                if self.filler:
                    connection.sendall(self.filler)

    def close(self) -> None:
        self.stop.set()
        self.thread.join()
        self.listener.close()


@pytest.fixture
def drip(monkeypatch):
    """Start a Dripper, with the fetch's total time limit cut to half a second."""
    monkeypatch.setattr(fetch_module, "TOTAL_TIMEOUT_S", 0.5)
    drippers: list[Dripper] = []

    def start(answer: bytes, filler: bytes = b"a") -> Dripper:
        drippers.append(Dripper(answer, filler))
        return drippers[-1]

    yield start
    for dripper in drippers:
        dripper.close()


def timed_fetch(url: str) -> tuple[AEPError, float]:
    started = time.monotonic()
    with pytest.raises(AEPError) as error:
        fetch_job_page(url, allow_http_hosts=LOCAL)
    return error.value, time.monotonic() - started


@pytest.mark.parametrize(
    "start",
    [
        b"HTTP/1.1 2",  # the status line
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nX-Filler: ",  # a header
    ],
)
def test_headers_that_drip_stop_at_the_total_time_limit(drip, start):
    error, took = timed_fetch(drip(start, filler=b"0" if start.endswith(b"2") else b"a").url())

    assert str(error) == "Couldn't fetch the job page: it took longer than 0.5 seconds."
    assert took < 2  # each byte comes well within a socket operation's own 15 seconds


def test_chunk_sizes_that_drip_stop_at_the_total_time_limit(drip):
    start = (
        b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nTransfer-Encoding: chunked\r\n\r\n"
        b"5\r\nhello\r\n1;x="
    )
    error, took = timed_fetch(drip(start).url())

    assert str(error) == "Couldn't fetch the job page: it took longer than 0.5 seconds."
    assert took < 2


def test_a_tls_handshake_that_never_ends_stops_at_the_total_time_limit(drip):
    error, took = timed_fetch(drip(b"", filler=b"").url("https"))

    assert str(error) == "Couldn't fetch the job page: it took longer than 0.5 seconds."
    assert took < 2


def test_a_slow_connection_leaves_the_tls_handshake_only_the_time_left(drip, monkeypatch):
    """The handshake gets the time left after the connect, not before it."""
    monkeypatch.setattr(fetch_module, "TOTAL_TIMEOUT_S", 1.0)
    connect = socket.socket.connect

    def slow_connect(sock, address):
        time.sleep(0.6)
        return connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", slow_connect)
    error, took = timed_fetch(drip(b"", filler=b"").url("https"))

    assert str(error) == "Couldn't fetch the job page: it took longer than 1.0 seconds."
    assert took < 1.4  # not 0.6 for the connect and then a whole second for the handshake


def test_a_slow_answer_within_the_limit_is_read(drip):
    page = b"<p>Quick enough</p>"
    start = b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\nContent-Length: %d\r\n\r\n%s"
    dripper = drip(start % (len(page), page), filler=b"")

    assert fetch_job_page(dripper.url(), allow_http_hosts=LOCAL) == "Quick enough"


@pytest.mark.parametrize(
    ("failure", "reason"),
    [
        (TimeoutError("x"), "timed out"),
        (urllib.error.URLError(TimeoutError("x")), "timed out"),
        (urllib.error.URLError(OSError(61, "Connection refused")), "Connection refused"),
        (ConnectionResetError(54, "Connection reset by peer"), "Connection reset by peer"),
    ],
)
def test_a_network_error_is_reported(failure, reason):
    def opener(request, timeout):
        assert timeout == 15
        raise failure

    with pytest.raises(AEPError) as error:
        fetch_job_page("https://jobs.example.invalid/1", opener=opener)
    assert str(error.value) == f"Couldn't fetch the job page: {reason}."
    assert error.value.hint == PASTE


# --- load_resume and load_job_post


@pytest.mark.parametrize("name", ["resume.txt", "resume.md", "RESUME.TXT"])
@pytest.mark.parametrize("load", [load_resume, load_job_post])
def test_a_text_file_loads_and_its_origin_is_only_the_name(tmp_path, load, name):
    path = tmp_path / name
    path.write_bytes("Robin Vale\r\nPython at Initrode \xff".encode("latin-1"))
    source = load(f"  {path} ", None)
    assert source == SourceText("Robin Vale\nPython at Initrode �", name)
    assert source.cut is False
    with pytest.raises(FrozenInstanceError):
        source.text = "other"


def test_a_home_relative_path_loads(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "cv.txt").write_text("Robin Vale")
    assert load_resume("~/cv.txt", None).text == "Robin Vale"


@pytest.mark.parametrize("load", [load_resume, load_job_post])
def test_a_pdf_with_text_loads_without_the_provider(sample_pdf, load):
    provider = FakeProvider([])
    assert load(str(sample_pdf), provider) == SourceText("Hello PDF", "sample.pdf")
    assert provider.requests == []


@pytest.mark.parametrize("load", [load_resume, load_job_post])
def test_a_scanned_pdf_without_a_provider_advises_a_screenshot(blank_pdf, load):
    with pytest.raises(AEPError) as error:
        load(str(blank_pdf), None)
    assert str(error.value) == "This PDF has no text to read."
    assert "screenshot" in error.value.hint and "paste" in error.value.hint


@pytest.mark.parametrize("pdf", [False, None])
def test_a_scanned_pdf_is_not_sent_to_a_provider_that_may_not_read_it(blank_pdf, pdf):
    provider = FakeProvider([], caps=Capabilities(True, pdf, True))
    with pytest.raises(AEPError, match="no text to read"):
        load_resume(str(blank_pdf), provider)
    assert provider.requests == []


@pytest.mark.parametrize("name", ["blank.pdf", "sample.png"])
def test_a_scanned_pdf_or_image_is_transcribed_in_one_request(blank_pdf, sample_png, name):
    path = blank_pdf.parent / name
    provider = FakeProvider(["  Robin Vale\nWidget Engineer\n"])
    assert load_resume(str(path), provider) == SourceText("Robin Vale\nWidget Engineer", name)
    [req] = provider.requests
    assert req.system == "Transcribe all text in the image exactly. Output only the text."
    assert [a.path for a in req.attachments] == [path]
    assert req.web_search is False
    assert req.max_tokens == 8000


@pytest.mark.parametrize("suffix", [".PNG", ".jpg", ".jpeg", ".webp"])
def test_each_image_type_is_transcribed_as_a_job_post(sample_png, suffix):
    path = sample_png.rename(sample_png.with_suffix(suffix))
    provider = FakeProvider(["Widget Engineer"])
    assert load_job_post(str(path), provider).text == "Widget Engineer"


def test_an_image_without_a_provider_names_setup(sample_png):
    with pytest.raises(AEPError) as error:
        load_resume(str(sample_png), None)
    assert "practice setup" in error.value.hint


def test_a_model_that_cannot_read_images_is_not_asked(sample_png):
    provider = FakeProvider([], caps=Capabilities(False, True, True))
    with pytest.raises(CapabilityError, match="fake can't read images"):
        transcribe_image(sample_png, provider)
    assert provider.requests == []


def test_the_provider_is_named_by_its_label(sample_png):
    """A real provider's name is looked up in RUNTIME_LABELS."""
    provider = FakeProvider([], caps=Capabilities(False, True, True))
    provider.name = "anthropic"
    with pytest.raises(CapabilityError) as error:
        load_resume(str(sample_png), provider)
    assert str(error.value) == "Claude (Anthropic) can't read images."


@pytest.mark.parametrize(("reply", "truncated"), [("Robin Va", True), ("  \n", False)])
def test_a_cut_off_or_empty_transcription_is_an_error(sample_png, reply, truncated):
    provider = FakeProvider([reply])
    provider.truncated = truncated
    with pytest.raises(AEPError) as error:
        load_resume(str(sample_png), provider)
    assert "sample.png" in str(error.value)
    assert "paste" in error.value.hint.lower()
    assert "Robin" not in str(error.value)


@pytest.mark.parametrize(("length", "cut"), [(MAX_SOURCE_CHARS, False), (40_001, True)])
def test_a_long_text_is_cut_and_says_so(tmp_path, length, cut):
    assert MAX_SOURCE_CHARS == 40_000
    path = tmp_path / "cv.txt"
    path.write_text("a" * length)
    source = load_resume(str(path), None)
    assert (len(source.text), source.cut) == (MAX_SOURCE_CHARS, cut)


def test_a_long_transcription_is_cut_too(sample_png):
    source = load_resume(str(sample_png), FakeProvider(["a" * 40_001]))
    assert (len(source.text), source.cut) == (MAX_SOURCE_CHARS, True)


@pytest.mark.parametrize("load", [load_resume, load_job_post])
def test_a_text_file_over_the_limit_is_refused(tmp_path, load):
    path = tmp_path / "cv.txt"
    path.write_bytes(b"a" * (MAX_FILE_BYTES + 1))
    with pytest.raises(AEPError, match="larger than 2 MB"):
        load(str(path), None)
    path.write_bytes(b"a" * MAX_FILE_BYTES)
    assert len(load(str(path), None).text) == MAX_SOURCE_CHARS


def test_the_size_limits_are_named_from_their_constants(tmp_path, monkeypatch, server):
    """The "2 MB" in each message is the constant's, and ingest has its own."""
    assert MAX_FILE_BYTES == MAX_BYTES == 2_000_000
    monkeypatch.setattr(ingest, "MAX_FILE_BYTES", 3_000_000)
    path = tmp_path / "cv.txt"
    path.write_bytes(b"a" * 3_000_001)
    with pytest.raises(AEPError, match="larger than 3 MB"):
        load_resume(str(path), None)
    path.write_bytes(b"a" * 2_500_000)  # over fetch's limit, under ingest's
    assert load_resume(str(path), None).cut
    monkeypatch.setattr(fetch_module, "MAX_BYTES", 1_500_000)
    with pytest.raises(AEPError, match="larger than 1.5 MB"):
        fetch(server.page("/big", b"<p>" + b"a" * 1_500_000))


def test_a_blank_file_is_an_error(tmp_path):
    path = tmp_path / "cv.txt"
    path.write_text(" \n\t\n")
    with pytest.raises(AEPError, match="No text found in cv.txt"):
        load_resume(str(path), None)


@pytest.mark.parametrize("name", ["missing.txt", "a" * 300])
def test_a_missing_file_is_named(tmp_path, name):
    with pytest.raises(AEPError, match="No file at") as error:
        load_resume(str(tmp_path / name), None)
    assert str(tmp_path / name) in str(error.value)


def test_a_folder_is_not_a_file(tmp_path):
    with pytest.raises(AEPError, match="No file at"):
        load_resume(str(tmp_path), None)


@pytest.mark.parametrize("load", [load_resume, load_job_post])
def test_an_unsupported_file_type_lists_what_works(tmp_path, load):
    path = tmp_path / "cv.docx"
    path.write_bytes(b"PK")
    with pytest.raises(AEPError) as error:
        load(str(path), None)
    assert str(error.value) == (
        "Can't read cv.docx: use a .txt, .md, .pdf, .png, .jpg, .jpeg or .webp file."
    )


@pytest.mark.parametrize(
    "url", ["https://jobs.example.invalid/1", "HTTPS://jobs.example.invalid/1"]
)
def test_a_job_post_url_is_fetched(monkeypatch, url):
    page = "Widget Engineer at Initrode. " * 11  # over 300 characters
    monkeypatch.setattr(ingest, "fetch_job_page", lambda u: f"{page}From {u}")
    assert load_job_post(f" {url}\n", None) == SourceText(f"{page}From {url}", url)


@pytest.mark.parametrize(("length", "thin"), [(1, True), (299, True), (300, False)])
def test_a_job_page_with_almost_no_text_is_refused(monkeypatch, length, thin):
    """A single-page-app job board returns little more than its title."""
    monkeypatch.setattr(ingest, "fetch_job_page", lambda u: "x" * length)
    if not thin:
        assert load_job_post("https://jobs.example.invalid/1", None).text == "x" * length
        return
    with pytest.raises(AEPError) as error:
        load_job_post("https://jobs.example.invalid/1", None)
    assert str(error.value) == "The page has almost no text; it may be built with JavaScript."
    assert error.value.hint == PASTE


def test_a_missing_file_ends_with_a_period_and_a_hint(tmp_path):
    with pytest.raises(AEPError) as error:
        load_resume(str(tmp_path / "cv.txt"), None)
    assert str(error.value) == f"No file at {tmp_path / 'cv.txt'}."
    assert error.value.hint == "Check the path, or paste the text instead."


# --- Typed or dropped sources, and pasted text


@pytest.mark.parametrize(
    ("typed", "tidied"),
    [
        ("  /cvs/cv.pdf \n", "/cvs/cv.pdf"),
        ("'/cvs/My CV.pdf'", "/cvs/My CV.pdf"),
        ('"/cvs/My CV.pdf"', "/cvs/My CV.pdf"),
        ("/cvs/My\\ CV\\ \\(1\\).pdf", "/cvs/My CV (1).pdf"),
        ("'/cvs/My\\ CV.pdf'", "/cvs/My\\ CV.pdf"),  # in quotes, a backslash is itself
        ("'/cvs/cv.pdf\"", "'/cvs/cv.pdf\""),  # quotes that don't match stay
        ("C:\\Users\\cv.pdf", "C:\\Users\\cv.pdf"),  # before a letter, a backslash stays
        ("https://x.example/jobs\\?id=1\\&ref=2", "https://x.example/jobs?id=1&ref=2"),
    ],
)
def test_a_typed_or_dropped_source_is_tidied(typed, tidied):
    assert ingest.tidy_path(typed) == tidied


def test_tidy_path_expands_the_home_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    assert ingest.tidy_path("~/My\\ CV.pdf") == f"{tmp_path}/My CV.pdf"
    assert ingest.tidy_path("'~/My CV.pdf'") == f"{tmp_path}/My CV.pdf"


def test_check_source_returns_a_loadable_source_without_reading_it(tmp_path):
    cv = tmp_path / "My CV.md"
    cv.write_text("Rosa Delgado")
    assert ingest.check_source(f"'{cv}'") == str(cv)
    url = "https://jobs.example.invalid/1"
    assert ingest.check_source(f" {url} ", job=True) == url
    with pytest.raises(AEPError, match="No file at https://"):
        ingest.check_source(url)  # a resume is never fetched


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://jobs.example.invalid/1", "Only https:// job pages are fetched."),
        ("https://uk.linkedin.com/jobs/view/1", "LinkedIn pages aren't fetched."),
        ("https://recruiter@jobs.example.invalid/1", "with a user name or password"),
        ("https://jobs.example.invalid:port/1", "That web address can't be read."),
        ("https://192.168.1.20/jobs/1", "That address is on a private network."),
    ],
)
def test_check_source_refuses_a_job_url_that_wont_be_fetched(url, message):
    """The checks fetch_job_page makes before it connects, made before consent is asked."""
    with pytest.raises(AEPError, match=message):
        ingest.check_source(url, job=True)


@pytest.mark.parametrize(
    "typed", ["www.example.invalid", "jobs.example.invalid/acme/7", "careers.initrode.co.uk/42"]
)
def test_a_job_web_address_without_a_scheme_asks_for_https(typed):
    with pytest.raises(AEPError) as error:
        ingest.check_source(typed, job=True)
    assert str(error.value) == "That looks like a web address: start it with https://"
    with pytest.raises(AEPError, match="That looks like a web address"):
        load_job_post(typed, None)
    with pytest.raises(AEPError, match="No file at"):
        ingest.check_source(typed)  # as a resume, it is only a missing file


def test_an_existing_file_named_like_a_web_address_is_read(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "jobs.example.com").mkdir()
    (tmp_path / "jobs.example.com" / "post.txt").write_text("Widget Engineer")
    assert ingest.check_source("jobs.example.com/post.txt", job=True) == "jobs.example.com/post.txt"


def test_pasted_text_is_cut_like_a_file_and_blank_is_an_error():
    long = "y" * (MAX_SOURCE_CHARS + 5)
    assert ingest.pasted_text(f"\n{long}\n") == SourceText(
        long[:MAX_SOURCE_CHARS], "pasted text", cut=True
    )
    with pytest.raises(AEPError, match="Nothing was pasted."):
        ingest.pasted_text(" \n\t")


@pytest.mark.parametrize(
    ("source", "origin"),
    [
        ("/cvs/My CV.pdf", "My CV.pdf"),
        ("https://jobs.example.invalid/1?x=2", "https://jobs.example.invalid/1?x=2"),
    ],
)
def test_the_origin_of_a_source_is_a_file_name_or_the_url(source, origin):
    assert ingest.source_origin(source) == origin


def test_a_fetched_page_with_no_text_is_an_error(monkeypatch):
    monkeypatch.setattr(ingest, "fetch_job_page", lambda u: "")
    with pytest.raises(AEPError, match="No text found") as error:
        load_job_post("https://jobs.example.invalid/1", None)
    assert error.value.hint == "Paste the text instead."


def test_a_plain_http_job_post_url_is_refused():
    with pytest.raises(AEPError, match="https"):
        load_job_post("http://127.0.0.1:9/job", None)


# --- ask_multiline


def test_fake_ui_pops_and_records_multiline_questions():
    ui = FakeUI(multilines=["line one\nline two"])
    assert ui.ask_multiline("Paste your resume") == "line one\nline two"
    assert ui.asked == [("ask_multiline", "Paste your resume", None)]


@pytest.mark.parametrize(
    ("typed", "expected"),
    [("one\n\n  .net\n.\nnot read\n", "one\n\n  .net"), ("one\ntwo", "one\ntwo"), ("", "")],
)
def test_rich_ui_reads_until_a_lone_dot_or_the_end(monkeypatch, capsys, typed, expected):
    monkeypatch.setattr(sys, "stdin", io.StringIO(typed))
    assert RichUI().ask_multiline("Paste the [job] post") == expected
    shown = " ".join(capsys.readouterr().out.split())
    assert shown == "Paste the [job] post (finish with a line holding only .)"


def test_rich_ui_takes_a_very_long_pasted_line_at_a_terminal():
    """A terminal's own line editing stops at 1024 bytes on macOS (4096 on Linux)."""
    code = (
        "from aep.ui import RichUI; from aep.ai.redact import install_global_redaction;"
        " install_global_redaction(); text = RichUI().ask_multiline('Paste');"
        " print('LENGTH', len(text))"
    )
    master, slave = os.openpty()
    child = subprocess.Popen([sys.executable, "-c", code], stdin=slave, stdout=slave, stderr=slave)
    os.close(slave)
    os.set_blocking(master, False)  # a full buffer either way must not stop the test
    seen = b""

    def exchange(data: bytes, marker: bytes) -> None:
        """Type data, reading what the child shows, until it has shown marker."""
        nonlocal seen
        deadline = time.monotonic() + 20
        while data or marker not in seen:
            assert time.monotonic() < deadline, f"no {marker!r} from the child"
            readable, writable, _ = select.select([master], [master] if data else [], [], 0.1)
            if readable:
                seen += os.read(master, 65536)
            if writable:
                data = data[os.write(master, data[:256]) :]

    try:
        exchange(b"", b"only .)")
        time.sleep(0.2)  # for input() to start
        exchange(b"a" * 6000 + b"\n.\n", b"LENGTH 6000")
    finally:
        child.kill()
        child.wait()
        os.close(master)


def test_shell_ui_multiline_ends_with_esc_enter_and_keeps_no_history():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        ui = ShellUI()
        inp.send_text("Robin Vale\rWidget Engineer\x1b\r")
        assert ui.ask_multiline("Paste your resume") == "Robin Vale\nWidget Engineer"
        inp.send_text("\x1b[A\x1b\r")  # arrow up finds nothing to bring back
        assert ui.ask_multiline("Paste your resume") == ""


def test_shell_ui_multiline_ends_at_ctrl_d():
    with create_pipe_input() as inp, create_app_session(input=inp, output=DummyOutput()):
        inp.send_text("\x04")
        assert ShellUI().ask_multiline("Paste your resume") == ""
