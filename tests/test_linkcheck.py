"""The link checker, against a server on this machine: nothing here reaches the internet."""

import threading
import urllib.error
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from typer.testing import CliRunner

from aep import cli
from aep.linkcheck import (
    annotation,
    append_step_summary,
    check_links,
    count_line,
    escape_command_data,
    page_urls,
    summary_markdown,
)

runner = CliRunner()


@pytest.fixture(autouse=True)
def outside_github_actions(monkeypatch):
    """This repo's own CI sets these; a test that wants one sets it itself."""
    for name in ("GITHUB_ACTIONS", "GITHUB_STEP_SUMMARY"):
        monkeypatch.delenv(name, raising=False)


class Handler(BaseHTTPRequestHandler):
    """The path says how to answer: /ok, /missing, /no-head-405, /no-head-403, /moved."""

    requests: list[tuple[str, str, dict[str, str]]]  # method, path, headers

    def do_HEAD(self):
        self._answer()

    def do_GET(self):
        self._answer()

    def _answer(self):
        self.requests.append((self.command, self.path, dict(self.headers)))
        status, headers = 200, {}
        if self.path == "/missing":
            status = 404
        elif self.path.startswith("/no-head-") and self.command == "HEAD":
            status = int(self.path.removeprefix("/no-head-"))
        elif self.path == "/moved":
            status, headers = 302, {"Location": "/ok", "Set-Cookie": "seen=1"}
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *args):
        pass


@pytest.fixture
def server(monkeypatch):
    """The base URL of a local server, and the requests it got."""
    monkeypatch.setenv("no_proxy", "*")
    requests = []
    handler = type("Recording", (Handler,), {"requests": requests})
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as httpd:
        thread = threading.Thread(target=httpd.serve_forever, args=(0.01,), daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{httpd.server_port}", requests
        finally:
            httpd.shutdown()


def test_only_the_broken_link_is_reported(server):
    base, _ = server

    assert check_links([f"{base}/ok", f"{base}/missing"]) == [(f"{base}/missing", "HTTP 404")]


def test_requests_name_the_checker_and_carry_no_cookie(server):
    base, requests = server

    assert check_links([f"{base}/moved", f"{base}/ok"]) == []

    assert len(requests) == 3  # /moved, the /ok it sends on to, then /ok itself
    for _, _, headers in requests:
        assert headers["User-Agent"] == "ai-engineer-path-linkcheck"
        assert "Cookie" not in headers


@pytest.mark.parametrize("status", [403, 405])
def test_a_refused_head_is_tried_again_with_get(server, status):
    base, requests = server

    assert check_links([f"{base}/no-head-{status}"]) == []

    assert [method for method, _, _ in requests] == ["HEAD", "GET"]


def test_other_failures_are_not_retried(server):
    base, requests = server

    check_links([f"{base}/missing"])

    assert [method for method, _, _ in requests] == ["HEAD"]


@pytest.mark.parametrize(
    ("error", "problem"),
    [
        (urllib.error.URLError("no such host"), "no such host"),
        # A reason with no text, as an SSL error with no message has: still a failure.
        (urllib.error.URLError(ConnectionRefusedError()), "ConnectionRefusedError"),
        (urllib.error.URLError(""), "URLError"),
        (TimeoutError("timed out"), "timed out"),
        (ConnectionResetError(), "ConnectionResetError"),
    ],
)
def test_a_link_that_cannot_be_reached_is_reported_and_the_rest_are_checked(error, problem):
    asked = []

    def opener(request, timeout):
        asked.append((request.full_url, timeout))
        raise error

    urls = ["https://a.example", "https://b.example"]

    assert check_links(urls, timeout_s=3, opener=opener) == [(url, problem) for url in urls]
    assert asked == [(url, 3) for url in urls]


def test_an_address_that_is_not_a_web_page_is_never_opened():
    def opener(request, timeout):
        raise AssertionError("opened")

    urls = ["file:///etc/passwd", "leetcode.com/problems/two-sum/"]

    assert check_links(urls, opener=opener) == [(url, "not an http(s) URL") for url in urls]


def test_dev_linkcheck_checks_resources_and_leetcode_links_once_each(
    cli_env, fixture_content, monkeypatch
):
    link = "https://leetcode.com/problems/two-sum/"
    for meta in fixture_content.glob("exercises/python/*/meta.yaml"):  # two share the link
        meta.write_text(f"{meta.read_text()}leetcode_link: {link}\n")
    asked = []
    monkeypatch.setattr(cli, "check_links", lambda urls: asked.extend(urls) or [])

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 0, result.output
    resources = cli.load_content(fixture_content).resources.values()
    assert sorted(asked) == sorted([link, *(r.url for r in resources)])
    assert f"{len(asked)} links checked, 0 broken, 0 not verified" in result.output


def test_dev_linkcheck_prints_failures_and_exits_1(cli_env, monkeypatch):
    url = "https://example.com/gone"
    monkeypatch.setattr(cli, "check_links", lambda urls: [(url, "HTTP 404")])

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 1
    assert f"{url}: HTTP 404" in result.output
    assert "1 broken, 0 not verified" in result.output


@pytest.mark.parametrize("status", [403, 429])
def test_dev_linkcheck_only_warns_when_a_site_refuses_the_checker(cli_env, monkeypatch, status):
    url = "https://example.com/guarded"
    monkeypatch.setattr(cli, "check_links", lambda urls: [(url, f"HTTP {status}")])

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 0, result.output
    assert f"warning: {url}: HTTP {status} (not verified: check it by hand)" in result.output
    assert "0 broken, 1 not verified" in result.output


def test_workflow_command_data_escapes_percent_first():
    assert escape_command_data("100% a\r\nb %0A") == "100%25 a%0D%0Ab %250A"


@pytest.mark.parametrize(
    ("problem", "line"),
    [
        ("HTTP 404", "::error::https://a.example/%2541: HTTP 404"),
        (
            "HTTP 429",
            "::warning::https://a.example/%2541: HTTP 429 (not verified: check it by hand)",
        ),
    ],
)
def test_an_annotation_is_an_error_or_a_warning_with_its_message_escaped(problem, line):
    assert annotation("https://a.example/%41", problem) == line


@pytest.mark.parametrize(("checked", "start"), [(0, "0 links"), (1, "1 link"), (2, "2 links")])
def test_the_count_says_link_for_exactly_one(checked, start):
    assert count_line(checked, 0, 0) == f"{start} checked, 0 broken, 0 not verified"


def test_the_step_summary_lists_the_broken_and_the_unverified_links():
    summary = summary_markdown(
        3, [("https://a.example", "HTTP 404")], [("https://b.example", "HTTP 403")]
    )

    assert summary == (
        "### Link check\n\n"
        "3 links checked, 1 broken, 1 not verified\n\n"
        "- https://a.example: HTTP 404\n"
        "- https://b.example: HTTP 403 (not verified: check it by hand)\n"
    )


def test_the_step_summary_of_a_clean_run_is_the_heading_and_the_count():
    assert summary_markdown(2, [], []) == (
        "### Link check\n\n2 links checked, 0 broken, 0 not verified\n"
    )


def _two_failures(monkeypatch):
    failures = [
        ("https://example.com/gone", "HTTP 404"),
        ("https://example.com/guarded", "HTTP 403"),
    ]
    monkeypatch.setattr(cli, "check_links", lambda urls: failures)


def test_dev_linkcheck_annotates_and_appends_a_summary_in_github_actions(
    cli_env, monkeypatch, tmp_path
):
    _two_failures(monkeypatch)
    summary = tmp_path / "summary.md"
    summary.write_text("earlier\n", encoding="utf-8")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 1, result.output
    lines = result.output.splitlines()
    assert lines[0] == "::error::https://example.com/gone: HTTP 404"
    assert lines[1] == (
        "::warning::https://example.com/guarded: HTTP 403 (not verified: check it by hand)"
    )
    assert lines[2].endswith("links checked, 1 broken, 1 not verified")
    assert len(lines) == 3
    written = summary.read_text(encoding="utf-8")
    assert written.startswith("earlier\n### Link check\n\n")
    assert f"{lines[2]}\n" in written
    assert "- https://example.com/gone: HTTP 404\n" in written
    assert "- https://example.com/guarded: HTTP 403 (not verified" in written


@pytest.mark.parametrize("value", [None, "", "false", "TRUE", "1"])
def test_dev_linkcheck_is_plain_outside_github_actions(cli_env, monkeypatch, tmp_path, value):
    _two_failures(monkeypatch)
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    if value is not None:
        monkeypatch.setenv("GITHUB_ACTIONS", value)

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    lines = result.output.splitlines()
    assert lines[:2] == [
        "https://example.com/gone: HTTP 404",
        "warning: https://example.com/guarded: HTTP 403 (not verified: check it by hand)",
    ]
    assert not summary.exists()


def test_dev_linkcheck_annotates_without_a_summary_file(cli_env, monkeypatch):
    _two_failures(monkeypatch)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 1, result.output
    assert "::error::https://example.com/gone: HTTP 404" in result.output


def test_a_step_summary_that_cannot_be_written_is_returned_as_a_problem(monkeypatch, tmp_path):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    assert append_step_summary("ok\n") is None

    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path))  # a directory
    assert str(tmp_path) in append_step_summary("lost\n")


@pytest.mark.parametrize(("failures", "code"), [([], 0), ([("https://a.example", "HTTP 404")], 1)])
def test_dev_linkcheck_only_warns_when_the_summary_cannot_be_written(
    cli_env, monkeypatch, tmp_path, failures, code
):
    monkeypatch.setattr(cli, "check_links", lambda urls: failures)
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path))  # a directory

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == code, result.output
    last = result.output.splitlines()[-1]
    assert last.startswith("::warning::could not write the step summary: ")
    assert str(tmp_path) in last


def test_dev_linkcheck_escapes_the_step_summary_warning(cli_env, monkeypatch):
    monkeypatch.setattr(cli, "check_links", lambda urls: [])
    monkeypatch.setattr(cli, "append_step_summary", lambda markdown: "50%\nx")
    monkeypatch.setenv("GITHUB_ACTIONS", "true")

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 0, result.output
    assert "::warning::could not write the step summary: 50%25%0Ax" in result.output


def test_dev_linkcheck_redacts_the_step_summary(cli_env, monkeypatch, tmp_path):
    key = "sk-ant-api03-" + "S" * 40
    monkeypatch.setattr(
        cli, "check_links", lambda urls: [(f"https://a.example/?k={key}", "HTTP 404")]
    )
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    runner.invoke(cli.app, ["dev", "linkcheck"])

    written = summary.read_text(encoding="utf-8")
    assert key not in written
    assert "[REDACTED]" in written


# --- the links in lesson pages ---------------------------------------------------------------


def test_page_urls_finds_markdown_links_autolinks_and_bare_addresses():
    page = (
        "See [the docs](https://a.example/docs) and <https://b.example/auto>,\n"
        "or https://c.example/bare. Again: [docs](https://a.example/docs).\n"
    )

    assert page_urls(page) == [
        "https://a.example/docs",
        "https://b.example/auto",
        "https://c.example/bare",
    ]


@pytest.mark.parametrize(
    ("text", "url"),
    [
        ("(the paper is [here](https://a.example/abs/1)).", "https://a.example/abs/1"),
        ("[w](https://a.example/Set_(maths)), then", "https://a.example/Set_(maths)"),
        ("[c](https://a.example/c#part)).", "https://a.example/c#part"),
        ('[t](https://a.example/t "A title")', "https://a.example/t"),
        ("**https://a.example/bold**", "https://a.example/bold"),
        ("'https://a.example/q?x=1&y=2';", "https://a.example/q?x=1&y=2"),
        ("[https://a.example/same](https://a.example/same)", "https://a.example/same"),
        ("| https://a.example/cell |", "https://a.example/cell"),
    ],
)
def test_page_urls_leaves_out_what_surrounds_an_address(text, url):
    assert page_urls(text) == [url]


def test_page_urls_skips_fenced_code():
    page = (
        "```python\nURL = 'https://in.example/backticks'\n```\n"
        "~~~\nhttps://in.example/tildes\n~~~\n"
        "- A step:\n\n    ````\n    ```\n    https://in.example/nested\n    ````\n\n"
        "> ```\n> https://in.example/quoted\n> ```\n"
        "https://out.example/after\n"
        "```\nhttps://in.example/never-closed\n"
    )

    assert page_urls(page) == ["https://out.example/after"]


@pytest.mark.parametrize(
    "block",
    [
        "- ```\n  https://in.example/code\n  ```\n",
        "1. ~~~bash\n   x\n   ~~~\n",
        "* - ```\n    https://in.example/code\n    ```\n",
        # A list marker inside a code block is code: it doesn't close the block.
        "```\n- ```\nhttps://in.example/code\n```\n",
    ],
)
def test_page_urls_reads_fences_on_list_marker_lines(block):
    assert page_urls(f"{block}\nhttps://out.example/after\n") == ["https://out.example/after"]


def test_page_urls_leaves_other_schemes_and_a_bare_scheme():
    assert page_urls("http://a.example, file:///etc/hosts and `https://` alone.") == []


def test_dev_linkcheck_checks_the_links_in_lesson_pages(course_content, monkeypatch):
    page = min((course_content / "courses/demo/01-demo-topic").glob("*.md"))
    text = page.read_text(encoding="utf-8")
    page.write_text(
        f"{text}\n[One](https://lesson.example/one), https://lesson.example/one\n",
        encoding="utf-8",
    )
    asked: list[str] = []
    monkeypatch.setattr(cli, "check_links", lambda urls: asked.extend(urls) or [])

    result = runner.invoke(cli.app, ["dev", "linkcheck"])

    assert result.exit_code == 0
    assert asked.count("https://lesson.example/one") == 1
    assert f"{len(asked)} links checked" in result.output
