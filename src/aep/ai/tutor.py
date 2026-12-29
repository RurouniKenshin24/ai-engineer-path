"""The tutor: which hint comes next, what each hint, question, recall follow-up and design
review asks the model, and consent.

A request about an exercise holds its prompt, the learner's code and their failing tests (the
walkthrough also gets the starter), never the reference solution. The prompts are Markdown
files in aep/ai/prompts, shipped inside the package.
"""

from __future__ import annotations

import os
import re
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from aep.ai.base import AIError, AIRequest, Attachment, Message
from aep.ai.guards import leaks_solution, remove_code_blocks
from aep.checker import CheckResult
from aep.config import RUNTIME_LABELS
from aep.content import DesignPrompt, Exercise, RecallQuestion
from aep.errors import AEPError, LockedError
from aep.progress import Progress

if TYPE_CHECKING:
    from aep.app import AppContext

HINT_LEVELS = 3
MAX_FAILURE_CHARS = 3000
# The max_tokens of the walkthrough, an answer and a design review, thinking included. Only the
# tokens used are billed; a short limit would cut a long reply off part way (hints 1 and 2 keep
# the default).
LONG_REPLY_TOKENS = 16_000
CONSENT_FLAG = "consent_tutor"
# What CONSENT_FLAG holds once the learner agrees: the question's version and every provider
# agreed to, "v3:anthropic,openai". A value from an older question counts for none, so a new
# version of the question asks everyone again: "yes" was v1's, and v2's named no design file.
CONSENT_VERSION = "v3"
_LEVEL_PROMPTS = {1: "nudge", 2: "approach", 3: "walkthrough"}
_CUT = "[…]"
NO_CODE_PLEASE = "Your previous reply included solution code. Reply again without any code."
CODE_REMOVED = "(Code removed — hints 1 and 2 never include solution code.)"


@dataclass(frozen=True)
class GuardedHint:
    """A hint 1 or 2 as the learner sees it, and what the leak guard did to get there."""

    text: str
    first_reply: str  # the model's first reply, before the guard looked at it
    retried: bool  # the first reply had solution code, so it was sent back once
    stripped: bool  # the second reply had solution code too, so the code was taken out


@cache
def load_prompt(name: str) -> str:
    """A prompt's text: preamble, nudge, approach, walkthrough, ask, recall_more or
    design_review."""
    return (files("aep.ai") / "prompts" / f"{name}.md").read_text(encoding="utf-8").strip()


def next_hint_level(progress: Progress, exercise_id: str) -> int:
    """1, 2 or 3: the level after the highest one used."""
    if not progress.hints_unlocked(exercise_id):
        raise LockedError("Hints unlock after you change the code and run a check that fails.")
    used = progress.max_hint_level(exercise_id)
    if used >= HINT_LEVELS:
        raise AEPError(
            "You've used all three hints.", hint="`practice solution` shows the reference."
        )
    return used + 1


def build_hint_request(
    ex: Exercise,
    level: int,
    code: str,
    result: CheckResult,
    previous_hints: Sequence[str],
    *,
    workspace: Path | None = None,
) -> AIRequest:
    """The preamble and the level's prompt as the system prompt; one user message with the
    exercise prompt, the learner's code, the failing tests and the earlier hints.

    Paths on this machine in the failing tests are named by role (see _by_role), the
    workspace's as <workspace>."""
    system = f"{load_prompt('preamble')}\n\n{load_prompt(_LEVEL_PROMPTS[level])}"
    parts = [("PROMPT", ex.prompt_text().strip()), ("CURRENT CODE", _fenced(code))]
    if level == HINT_LEVELS:  # its code must keep the starter's signature
        parts.append(("STARTER CODE", _fenced(ex.starter_path.read_text(encoding="utf-8"))))
    parts.append(("FAILING TESTS", _failures(result, workspace)))
    if previous_hints:
        earlier = (f"Hint {n}:\n{text}" for n, text in enumerate(previous_hints, start=1))
        parts.append(("EARLIER HINTS", "\n\n".join(earlier)))
    request = AIRequest(system=system, messages=(Message("user", _labelled(parts)),))
    if level == HINT_LEVELS:
        request = replace(request, max_tokens=LONG_REPLY_TOKENS)
    return request


def guarded_hint(
    request: AIRequest, symbols: Sequence[str], reply: Callable[[AIRequest], str]
) -> GuardedHint:
    """Hint 1 or 2: the reply to request, with no solution code in it.

    reply returns the model's whole reply to a request. A reply with solution code (see
    guards.leaks_solution, with the starter's symbols) is sent back once; if the second has
    code too, the code is taken out. A hint that was all code is an AIError.
    """
    first = text = reply(request)
    if not leaks_solution(text, symbols):
        return GuardedHint(text, first, retried=False, stripped=False)
    retry = (*request.messages, Message("assistant", text), Message("user", NO_CODE_PLEASE))
    text = reply(replace(request, messages=retry))
    if not leaks_solution(text, symbols):
        return GuardedHint(text, first, retried=True, stripped=False)
    prose = remove_code_blocks(text)
    if not prose:
        raise AIError(
            "The model's hint was all solution code, so it isn't shown.",
            hint="Try again, or choose another model with `practice setup`.",
        )
    return GuardedHint(f"{prose}\n\n{CODE_REMOVED}", first, retried=True, stripped=True)


def build_ask_request(
    question: str,
    *,
    exercise: Exercise | None = None,
    code: str = "",
    result: CheckResult | None = None,
    attachments: Sequence[Attachment] = (),
    web: bool = False,
    workspace: Path | None = None,
    course_page: tuple[str, str] | None = None,
) -> AIRequest:
    """The preamble and the ask prompt as the system prompt; the question as the message.

    For a question about an exercise, the message first holds its prompt, the learner's code
    and the failing tests (result, its paths named by role as in build_hint_request), then
    the question.

    course_page, the (topic title, page title) of the lesson page last shown, puts a line
    naming both before all of that. The lesson's text is not sent.
    """
    system = f"{load_prompt('preamble')}\n\n{load_prompt('ask')}"
    parts: list[tuple[str, str]] = []
    if course_page is not None:
        topic, page = course_page
        line = f'The learner last read the course topic "{topic}", page "{page}".'
        parts.append(("COURSE PAGE", line))
    if exercise is not None:
        assert result is not None, "a question about an exercise comes with its tests' result"
        parts += [
            ("PROMPT", exercise.prompt_text().strip()),
            ("CURRENT CODE", _fenced(code)),
            (
                "FAILING TESTS",
                "None: every test passes." if result.all_passed else _failures(result, workspace),
            ),
        ]
    text = _labelled([*parts, ("QUESTION", question)]) if parts else question
    return AIRequest(
        system=system,
        messages=(Message("user", text),),
        attachments=tuple(attachments),
        web_search=web,
        max_tokens=LONG_REPLY_TOKENS,
    )


def build_recall_more_request(
    question: RecallQuestion, learner_answer: str, correct: bool
) -> AIRequest:
    """The preamble and the recall_more prompt; the message holds the question, its answer and
    explanation, and the learner's answer and whether it was right."""
    parts = [("RECALL QUESTION", question.question.strip())]
    if question.code is not None:
        parts.append(("CODE", _fenced(question.code)))
    if question.choices is not None:
        parts.append(("CHOICES", "\n".join(f"- {choice}" for choice in question.choices)))
    parts += [
        ("CORRECT ANSWER", question.answer.strip()),
        ("EXPLANATION", question.explanation.strip()),
        ("THEIR ANSWER", learner_answer.strip() or "(blank)"),
        ("RESULT", "Correct." if correct else "Not correct."),
    ]
    system = f"{load_prompt('preamble')}\n\n{load_prompt('recall_more')}"
    return AIRequest(system=system, messages=(Message("user", _labelled(parts)),))


def build_design_review_request(prompt: DesignPrompt, design: str) -> AIRequest:
    """The preamble and the design_review prompt; the message holds the design prompt, its
    checklist numbered one item a line, and the learner's design (redacted by the caller),
    last."""
    checklist = "\n".join(f"{n}. {item}" for n, item in enumerate(prompt.checklist, start=1))
    parts = [
        ("DESIGN PROMPT", prompt.prompt.strip()),
        ("CHECKLIST", checklist),
        ("THEIR DESIGN", design.strip()),
    ]
    system = f"{load_prompt('preamble')}\n\n{load_prompt('design_review')}"
    return AIRequest(
        system=system, messages=(Message("user", _labelled(parts)),), max_tokens=LONG_REPLY_TOKENS
    )


def ensure_consent(
    ctx: AppContext,
    kind: Literal["tutor", "prep"],
    provider: str,
    *,
    resume: str | None = None,
    job: str | None = None,
    web_search: bool = True,
) -> bool:
    """Whether the learner agrees to send their work to provider (a config name), named in
    the question by its runtime label.

    The tutor asks until the learner says yes to this provider, one yes covering hints, questions,
    recall follow-ups and design reviews. Every provider agreed to is kept in the progress store,
    so switching to a new one asks, and switching back to one agreed to before doesn't. Prep asks
    every run: a resume is more personal than an exercise. Its question names where the resume
    and the job post come from (their origins: a file's name, a URL or "pasted text"), the
    practice counts the study plan is sent and, unless web_search is False because the provider
    can't search, that the company research searches the web. Nothing is stored for it.
    """
    label = RUNTIME_LABELS.get(provider, provider)
    if kind == "prep":
        resume_part = f"your resume ({resume})" if resume else "your resume"
        job_part = f"the job post ({job})" if job else "the job post"
        search = ", which also searches the web for the company, without your resume"
        return ctx.ui.confirm(
            f"Prep sends {resume_part}, {job_part} and your practice counts to {label}"
            f"{search if web_search else ''}. Continue?"
        )
    agreed = consented_providers(ctx.progress.get_flag(CONSENT_FLAG))
    if provider in agreed:
        return True
    if not ctx.ui.confirm(
        f"AI help sends what you ask about to {label}: your question and any files you attach; "
        "for an exercise, its prompt, your code and the failing test output; for a design "
        "review, the design prompt, its checklist and your design file; and, after you read a "
        "course page, its topic and page titles. Allow this from now on?"
    ):
        return False
    providers = ",".join(sorted(agreed | {provider}))
    ctx.progress.set_flag(CONSENT_FLAG, f"{CONSENT_VERSION}:{providers}")
    return True


def consented_providers(flag: str | None) -> frozenset[str]:
    """The providers a stored CONSENT_FLAG value agrees to: none unless it is this version's."""
    version, colon, providers = (flag or "").partition(":")
    if version != CONSENT_VERSION or not colon:
        return frozenset()
    return frozenset(name for name in providers.split(",") if name)


def empty_reply_error() -> AIError:
    """For a reply with no text, as when a thinking model spends max_tokens on thinking."""
    return AIError(
        "The model sent an empty reply.",
        hint="Try again, or choose another model with `practice setup`.",
    )


def _failures(result: CheckResult, workspace: Path | None) -> str:
    """Each failing test's name and message; the end of the output when no test ran. Paths
    are named by role before either is cut to MAX_FAILURE_CHARS."""
    failed = [test for test in result.tests if not test.passed]
    if result.status == "failed" and failed:
        text = "\n\n".join(f"{test.name}\n{test.message}".rstrip() for test in failed)
        text = _by_role(text, workspace)
        if len(text) <= MAX_FAILURE_CHARS:
            return text
        return text[: MAX_FAILURE_CHARS - len(_CUT) - 1] + "\n" + _CUT
    if result.status == "timeout":
        heading = f"The tests timed out after {result.duration_s:.0f}s. The end of the output:"
    else:
        heading = "The tests didn't run. The end of pytest's output:"
    room = MAX_FAILURE_CHARS - len(heading) - 1
    output = _by_role(result.output, workspace).strip()
    if len(output) > room:
        output = _CUT + "\n" + output[-(room - len(_CUT) - 1) :]
    return f"{heading}\n{output}"


# Where a folder's path ends: no name character after it, nor a dot followed by one, so
# /Users/al.bak isn't /Users/al, but /Users/al at the end of a sentence is.
_NOT_BEFORE_A_NAME = r"(?![\w-]|\.[\w-])"
# Where the temp folder's path starts: no name character before it, so /var/tmp isn't
# /var<tmp> (a slash may come before, as in file:///tmp).
_NOT_AFTER_A_NAME = r"(?<![\w.~-])"
_TMP, _HOME = "<tmp>", "~"


def _by_role(text: str, workspace: Path | None) -> str:
    """The text with this machine's folders named by role: the workspace as <workspace>, the
    temp folder as <tmp> and the home folder as ~. Their paths can hold the learner's account
    name, and pytest's output quotes them. Longest first, so a folder inside another goes
    whole. A folder's path ends at a whole name (so /Users/al.bak stays, but /Users/al at the
    end of a sentence goes). The workspace and the home folder go wherever they are, inside a
    longer path too, such as a backup's (/Volumes/Backup/Users/al): there the home folder is
    <home>, since ~ would read as part of a name. The temp folder, which holds no account
    name, goes only as a whole path, so /var/tmp isn't /var<tmp>."""
    roots: dict[str, str] = {}
    named = [(Path(tempfile.gettempdir()), _TMP), (Path.home(), _HOME)]
    if workspace is not None:
        named.insert(0, (workspace, "<workspace>"))
    for path, name in named:
        for form in (str(path), os.path.realpath(path)):
            if form.strip("/"):  # never the root folder
                roots.setdefault(form.rstrip("/"), name)
    for root in sorted(roots, key=len, reverse=True):
        name = roots[root]
        start = _NOT_AFTER_A_NAME if name == _TMP else ""
        pattern = start + re.escape(root) + _NOT_BEFORE_A_NAME
        text = re.sub(pattern, lambda found, name=name: _role(found, name), text)
    return text


def _role(found: re.Match[str], name: str) -> str:
    """The folder's role name; the home folder inside a longer path is <home>, not ~."""
    inside = found.start() > 0 and re.match(r"[\w.~-]", found.string[found.start() - 1])
    return "<home>" if name == _HOME and inside else name


def _labelled(parts: Sequence[tuple[str, str]]) -> str:
    """Each part under its label, as the preamble describes them."""
    return "\n\n".join(f"{title}\n{body}" for title, body in parts)


def _fenced(code: str) -> str:
    """The code in a ```python block, fenced longer than any run of backticks inside it."""
    longest = max((len(run) for run in re.findall(r"`+", code)), default=0)
    fence = "`" * max(3, longest + 1)
    return f"{fence}python\n{code.rstrip()}\n{fence}"
