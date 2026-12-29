"""Check that the links in the content still answer.

A developer tool, run by hand and weekly in CI (`practice dev linkcheck`); the learner's app
never calls it. It sends no cookies and no keys, only the address and its own name.

A 403 or 429 is a site turning away automated requests, not a sign that the page has gone:
leetcode.com answers 403 to every one. Failing on those would leave the weekly check always
red, so they are reported as not verified instead, for a person to open now and then.

A green run's log is rarely opened, so in GitHub Actions each failing link is also an annotation
on the run, and the run's summary lists them.
"""

import os
import re
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from http.client import HTTPException
from pathlib import Path

from aep.ai.redact import redact

USER_AGENT = "ai-engineer-path-linkcheck"
_RETRY_WITH_GET = (403, 405)  # some servers refuse HEAD but serve the page
_REFUSALS = ("HTTP 403", "HTTP 429")

# A line that opens or closes a fenced code block, inside a list item or a quote too.
_FENCE = re.compile(
    r"[ \t>]*(?P<item>(?:(?:[-*+]|\d+[.)])[ \t]+)*)(?P<marks>`{3,}|~{3,})(?P<info>.*)"
)
# Ends at a space, a quote mark, a backtick, an angle or square bracket, or a table's bar.
_PAGE_URL = re.compile(r"""https://[^\s<>"`\[\]|]+""")
_TRAILING = ".,;:!?*~'"  # punctuation or emphasis after an address, not part of it


def page_urls(markdown: str) -> list[str]:
    """The https:// addresses in a lesson page, each once, in order: of Markdown links,
    <autolinks> and bare ones. Those in fenced code blocks are examples, and are left out."""
    found: dict[str, None] = {}
    fence = ""  # the marks that opened the code block being read
    for line in markdown.splitlines():
        mark = _FENCE.match(line)
        if fence:  # a list marker here is code, not a closing line
            closes = mark and not mark["item"] and not mark["info"].strip()
            if closes and mark["marks"].startswith(fence):
                fence = ""
        elif mark and not (mark["marks"][0] == "`" and "`" in mark["info"]):  # else inline code
            fence = mark["marks"]
        else:
            for match in _PAGE_URL.finditer(line):
                url = _trimmed(match[0])
                if url != "https://":
                    found[url] = None
    return list(found)


def _trimmed(url: str) -> str:
    """The address without what follows it in the sentence. A closing bracket stays only if
    the address opened it, as some Wikipedia addresses do."""
    while True:
        shorter = url.rstrip(_TRAILING)
        for opening, closing in ("()", "{}"):
            if shorter.endswith(closing) and shorter.count(closing) > shorter.count(opening):
                shorter = shorter[:-1]
        if shorter == url:
            return url
        url = shorter


def check_links(
    urls: Iterable[str], *, timeout_s: float = 10.0, opener: Callable = urllib.request.urlopen
) -> list[tuple[str, str]]:
    """Ask for each link's headers, or the page where that is refused, and return
    (url, problem) for those that fail."""
    failures = []
    for url in urls:
        if problem := _problem(url, timeout_s, opener):
            failures.append((url, problem))
    return failures


def is_refusal(problem: str) -> bool:
    """True if the site turned the checker away, which leaves the link unverified."""
    return problem in _REFUSALS


def in_github_actions() -> bool:
    return os.environ.get("GITHUB_ACTIONS") == "true"


def failure_line(url: str, problem: str) -> str:
    """A failing link as the log and the summary show it."""
    note = " (not verified: check it by hand)" if is_refusal(problem) else ""
    return f"{url}: {problem}{note}"


def count_line(checked: int, broken: int, unverified: int) -> str:
    noun = "link" if checked == 1 else "links"
    return f"{checked} {noun} checked, {broken} broken, {unverified} not verified"


def escape_command_data(text: str) -> str:
    """The message of a GitHub workflow command, which has to stay on one line."""
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def annotation(url: str, problem: str) -> str:
    """The workflow command that shows a failing link on the run's page."""
    command = "warning" if is_refusal(problem) else "error"
    return f"::{command}::{escape_command_data(failure_line(url, problem))}"


def summary_markdown(
    checked: int, broken: list[tuple[str, str]], unverified: list[tuple[str, str]]
) -> str:
    lines = ["### Link check", "", count_line(checked, len(broken), len(unverified))]
    if broken or unverified:
        lines.append("")
        lines += [f"- {failure_line(url, problem)}" for url, problem in [*broken, *unverified]]
    return "\n".join(lines) + "\n"


def append_step_summary(markdown: str) -> str | None:
    """Add to the run's summary, where GitHub Actions names a file for one. Returns why the file
    couldn't be written, if it couldn't: that is no reason to fail the check."""
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        try:
            with Path(path).open("a", encoding="utf-8") as summary:
                summary.write(redact(markdown))  # a file of its own, past the redacting streams
        except OSError as error:
            return str(error) or type(error).__name__
    return None


def _problem(url: str, timeout_s: float, opener: Callable) -> str | None:
    if not url.startswith(("https://", "http://")):
        return "not an http(s) URL"  # urlopen would also read file: URLs
    for method in ("HEAD", "GET"):
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT}, method=method)
        try:
            with opener(request, timeout=timeout_s):
                return None
        except urllib.error.HTTPError as error:
            error.close()
            if method == "GET" or error.code not in _RETRY_WITH_GET:
                return f"HTTP {error.code}"
        except urllib.error.URLError as error:
            # Never "": a falsy problem would pass the link.
            reason = error.reason
            fallback = type(reason).__name__ if isinstance(reason, BaseException) else "URLError"
            return str(reason) or fallback
        except (OSError, HTTPException, ValueError) as error:
            return str(error) or type(error).__name__
    return None
