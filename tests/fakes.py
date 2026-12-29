"""Test doubles."""

import io
from collections.abc import Generator, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager, nullcontext
from itertools import islice
from typing import Any

from keyring.backend import KeyringBackend
from keyring.errors import PasswordDeleteError
from rich.console import Console, RenderableType

from aep.ai.base import AIRequest, AIResponse, Done, StreamEvent, TextDelta
from aep.ai.capabilities import Capabilities
from aep.content import RecallQuestion
from aep.errors import Cancelled


class FakeUI:
    """A UI that answers from queues and records what was shown as plain text.

    It doesn't redact. Every question goes into `asked` as (kind, prompt, options), with
    options None except for choose. Each choose's default, an index or None, goes into
    `defaults`, in order. A choice of None is Enter: it takes the question's default.
    """

    def __init__(
        self,
        *,
        confirms: Iterable[bool] = (),
        choices: Iterable[int | None] = (),
        texts: Iterable[str] = (),
        secrets: Iterable[str] = (),
        multilines: Iterable[str] = (),
        cancel_after: int | None = None,
    ) -> None:
        self.confirms = list(confirms)
        self.choices = list(choices)
        self.texts = list(texts)
        self.secrets = list(secrets)
        self.multilines = list(multilines)
        self.cancel_after = cancel_after
        self.output: list[str] = []
        self.asked: list[tuple[str, str, list[str] | None]] = []
        self.defaults: list[int | None] = []  # each choose's default, in order

    @property
    def text(self) -> str:
        return "\n".join(self.output)

    def show(self, renderable: RenderableType) -> None:
        console = Console(record=True, width=100, color_system=None, file=io.StringIO())
        console.print(renderable, crop=False)  # as RichUI prints
        self.output.append(console.export_text())

    def confirm(self, question: str, *, default: bool = False) -> bool:
        self.asked.append(("confirm", question, None))
        return _pop(self.confirms, "confirm", question)

    def choose(self, question: str, options: Sequence[str], *, default: int | None = None) -> int:
        self.asked.append(("choose", question, list(options)))
        self.defaults.append(default)
        choice = _pop(self.choices, "choice", question)
        if choice is None:
            if default is None:
                raise AssertionError(f"Enter, with no default: {question}")
            return default
        return choice

    def ask_text(self, prompt: str) -> str:
        self.asked.append(("ask_text", prompt, None))
        return _pop(self.texts, "text", prompt)

    def ask_secret(self, prompt: str) -> str:
        self.asked.append(("ask_secret", prompt, None))
        return _pop(self.secrets, "secret", prompt)

    def ask_multiline(self, prompt: str) -> str:
        self.asked.append(("ask_multiline", prompt, None))
        return _pop(self.multilines, "multiline", prompt)

    def stream_markdown(self, chunks: Iterable[str]) -> str:
        iterator = iter(chunks)
        if self.cancel_after is None:
            parts = list(iterator)
        else:
            parts = list(islice(iterator, self.cancel_after))
            if len(parts) == self.cancel_after:
                close = getattr(iterator, "close", None)
                if close is not None:
                    close()
                self.output.append("(cancelled)")
                raise Cancelled("Cancelled.")
        text = "".join(parts)
        self.output.append(text)
        return text

    def busy(self, text: str) -> AbstractContextManager[None]:
        return nullcontext()


class AnsweringUI(FakeUI):
    """A FakeUI that answers each short question with its right answer, found by the question
    shown just before, or with "wrong" for a question of a topic in `wrong`. For questions
    asked in an order the test doesn't know, as a course test's are."""

    def __init__(
        self,
        questions: Mapping[str, RecallQuestion],
        *,
        wrong: Iterable[str] = (),
        **queues: Any,
    ) -> None:
        super().__init__(**queues)
        missed = set(wrong)
        self.answers = {
            q.question: "wrong" if q.topic in missed else q.answer for q in questions.values()
        }

    def ask_text(self, prompt: str) -> str:
        if prompt != "Your answer":
            return super().ask_text(prompt)
        self.asked.append(("ask_text", prompt, None))
        card = self.output[-1]
        for question, answer in self.answers.items():
            if question in card:
                return answer
        raise AssertionError(f"no known question in: {card}")


_EVERYTHING = Capabilities(images=True, pdf=True, web_search=True)


class FakeProvider:
    """An AI provider that answers from a queue and records the requests. Set truncated to
    end every reply as cut off at the length limit."""

    name = "fake"
    model = "fake-model"
    truncated = False

    def __init__(self, replies: list[str], caps: Capabilities = _EVERYTHING):
        self.replies = list(replies)
        self.caps = caps
        self.requests: list[AIRequest] = []
        self.closed = False  # set when a stream ends or is closed

    def capabilities(self) -> Capabilities:
        return self.caps

    def stream(self, req: AIRequest) -> Generator[StreamEvent, None, None]:
        self.requests.append(req)
        reply = _pop(self.replies, "reply", req.messages[-1].text)
        third = len(reply) // 3
        try:
            for chunk in (reply[:third], reply[third : 2 * third], reply[2 * third :]):
                yield TextDelta(chunk)
            yield Done(AIResponse(reply, truncated=self.truncated))
        finally:
            self.closed = True


class MemoryKeyring(KeyringBackend):
    """A keychain in a dict, so tests never touch the real one.

    Set `error` to make every call raise it, as a locked or missing keychain does. It has no
    priority, so keyring never picks it on its own.
    """

    def __init__(self) -> None:
        super().__init__()
        self.passwords: dict[tuple[str, str], str] = {}
        self.error: Exception | None = None

    def get_password(self, service: str, username: str) -> str | None:
        self._fail_if_asked_to()
        return self.passwords.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self._fail_if_asked_to()
        self.passwords[(service, username)] = password

    def delete_password(self, service: str, username: str) -> None:
        self._fail_if_asked_to()
        if self.passwords.pop((service, username), None) is None:
            raise PasswordDeleteError("Password not found")

    def _fail_if_asked_to(self) -> None:
        if self.error is not None:
            raise self.error


def _pop[T](queue: list[T], kind: str, prompt: str) -> T:
    if not queue:
        raise AssertionError(f"unexpected {kind}: {prompt}")
    return queue.pop(0)
