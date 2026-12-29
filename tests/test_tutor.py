"""The hint ladder: locking, levels, consent, the leak guard and the walkthrough."""

import io
import tempfile

import pytest
from fakes import FakeProvider, FakeUI
from rich.console import Console

from aep import services
from aep.ai import tutor
from aep.ai.base import AIError, AIRequest, Message, TextDelta
from aep.ai.tutor import (
    GuardedHint,
    build_ask_request,
    build_hint_request,
    ensure_consent,
    guarded_hint,
    next_hint_level,
)
from aep.checker import CheckedTest, CheckResult
from aep.errors import AEPError, LockedError, NotConfiguredError
from aep.services import check, hint, open_exercise
from aep.ui import RichUI
from aep.workspace import solution_path

EXERCISE = "py-99-demo"
FAILING_ADD = "def add(a, b):\n    return a - b\n"
SOLVED_ADD = "def add(a, b):\n    return a + b\n"
LEAKY = "Like this:\n\n```python\ndef add(a, b):\n    result = a + b\n    return result\n```\n"
WALKTHROUGH = (
    'The walkthrough shows a full solution and marks this exercise "solved with help". Continue?'
)
RETRY = "Your previous reply included solution code. Reply again without any code."
CODE_REMOVED = "(Code removed — hints 1 and 2 never include solution code.)"


class RecordingUI(FakeUI):
    """A FakeUI that also records the busy texts and each question's default."""

    def __init__(self, **queues):
        super().__init__(**queues)
        self.busy_texts = []
        self.defaults = []

    def busy(self, text):
        self.busy_texts.append(text)
        return super().busy(text)

    def confirm(self, question, *, default=False):
        self.defaults.append(default)
        return super().confirm(question, default=default)


class BrokenStream(FakeProvider):
    """Sends `before` as text, then the connection drops."""

    def __init__(self, before):
        super().__init__([])
        self.before = before

    def stream(self, req):
        self.requests.append(req)
        try:
            for chunk in self.before:
                yield TextDelta(chunk)
            raise AIError("The connection dropped.")
        finally:
            self.closed = True


def make_failed_attempt(ctx, code=FAILING_ADD):
    """Open the demo exercise, change it and fail a check, which unlocks hints."""
    open_exercise(ctx)
    solution_path(ctx.workspace_root, EXERCISE).write_text(code)
    assert check(ctx).record.newly_unlocked


def use_two_hints(ctx):
    """As if the nudge and the approach had been shown, with consent given."""
    ctx.progress.record_help(EXERCISE, "hint1", "Nudge text.")
    ctx.progress.record_help(EXERCISE, "hint2", "Approach text.")
    ctx.progress.set_flag("consent_tutor", "v3:fake")


def help_kinds(ctx):
    return [kind for kind, _ in ctx.progress.help_events(EXERCISE)]


def request_text(req):
    return "\n".join([req.system, *(message.text for message in req.messages)])


# --- Locking and levels ----------------------------------------------------------------------


def test_hints_locked_until_edit_and_failed_check(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    open_exercise(ai_ctx)
    with pytest.raises(LockedError) as info:
        hint(ai_ctx)
    assert str(info.value) == "Hints unlock after you change the code and run a check that fails."

    check(ai_ctx)  # the untouched starter fails, but that doesn't unlock hints
    with pytest.raises(LockedError):
        hint(ai_ctx)
    assert ai_ctx.fake.requests == []


def test_levels_progress_and_are_recorded(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b.", "Use a dict."])
    make_failed_attempt(ai_ctx)

    assert hint(ai_ctx) == "Look at test_b."
    assert hint(ai_ctx) == "Use a dict."

    req = ai_ctx.fake.requests[-1]
    assert "Look at test_b." in req.messages[-1].text
    assert [k for k, _ in ai_ctx.progress.help_events(EXERCISE)] == ["hint1", "hint2"]
    assert ai_ctx.progress.help_events(EXERCISE)[1] == ("hint2", "Use a dict.")
    assert "Hint 1 of 3" in ai_ctx.ui.output[0] and "Look at test_b." in ai_ctx.ui.output[0]
    assert "Hint 2 of 3" in ai_ctx.ui.output[1]


def test_next_hint_level(ctx):
    open_exercise(ctx)
    solution_path(ctx.workspace_root, EXERCISE).write_text(FAILING_ADD)
    check(ctx)
    assert next_hint_level(ctx.progress, EXERCISE) == 1
    ctx.progress.record_help(EXERCISE, "hint1")
    ctx.progress.record_help(EXERCISE, "ask")
    assert next_hint_level(ctx.progress, EXERCISE) == 2


def test_after_three_hints_the_reference_is_next(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)
    ai_ctx.progress.record_help(EXERCISE, "hint3", "Walkthrough.")

    with pytest.raises(AEPError) as info:
        hint(ai_ctx)

    assert str(info.value) == "You've used all three hints."
    assert info.value.hint == "`practice solution` shows the reference."


def test_levels_one_and_two_wait_under_a_spinner(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b."])
    ai_ctx.ui = RecordingUI(confirms=[True])
    make_failed_attempt(ai_ctx)

    hint(ai_ctx)

    assert ai_ctx.ui.busy_texts == ["Running tests…", "Thinking…"]


def test_hint_by_id(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Check the sign."])
    make_failed_attempt(ai_ctx)
    ai_ctx.ui.confirms.insert(0, True)  # leaving the unsolved demo for another exercise
    open_exercise(ai_ctx, exercise_id="py-99-double")

    assert hint(ai_ctx, EXERCISE) == "Check the sign."
    assert ai_ctx.progress.help_events("py-99-double") == []


# --- The walkthrough -------------------------------------------------------------------------


def test_walkthrough_needs_confirmation(make_ai_ctx):
    ai_ctx = make_ai_ctx([], confirms=[False])
    ai_ctx.ui = RecordingUI(confirms=[False])
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    assert hint(ai_ctx) == ""

    assert ai_ctx.ui.asked == [("confirm", WALKTHROUGH, None)]
    assert ai_ctx.ui.defaults == [False]
    assert ai_ctx.fake.requests == []
    assert help_kinds(ai_ctx) == ["hint1", "hint2"]


def test_walkthrough_streams_and_is_recorded(make_ai_ctx):
    text = "1. Add them.\n\n```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```"
    ai_ctx = make_ai_ctx([text])
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    assert hint(ai_ctx) == text

    assert "Hint 3 of 3" in ai_ctx.ui.output[0]
    assert ai_ctx.ui.output[1] == text  # streamed: FakeUI records the joined chunks
    assert ai_ctx.progress.help_events(EXERCISE)[-1] == ("hint3", text)
    req = ai_ctx.fake.requests[0]
    assert "Nudge text." in req.messages[-1].text and "Approach text." in req.messages[-1].text
    assert req.messages[-1].text.index("Nudge text.") < req.messages[-1].text.index("Approach")


CUT_OFF = "The reply was cut off at the length limit."


def test_a_walkthrough_cut_off_at_the_length_limit_says_so_and_still_counts(make_ai_ctx):
    text = "1. Add them.\n\n```python\ndef add(a: int, b: int) -> int:\n    return a"
    ai_ctx = make_ai_ctx([text])
    ai_ctx.fake.truncated = True
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    assert hint(ai_ctx) == text

    assert ai_ctx.ui.output[1] == text
    assert ai_ctx.ui.output[2].strip() == CUT_OFF
    assert ai_ctx.progress.help_events(EXERCISE)[-1] == ("hint3", text)  # help was shown


def test_a_hint_cut_off_at_the_length_limit_says_so(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at what your function does with"])
    ai_ctx.fake.truncated = True
    make_failed_attempt(ai_ctx)

    hint(ai_ctx)

    assert "Look at what your function does with" in ai_ctx.ui.output[-2]
    assert ai_ctx.ui.output[-1].strip() == CUT_OFF
    assert help_kinds(ai_ctx) == ["hint1"]


def test_a_whole_reply_has_no_cut_off_note(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b."])
    make_failed_attempt(ai_ctx)

    hint(ai_ctx)

    assert CUT_OFF not in ai_ctx.ui.text


def test_walkthrough_cancelled_after_one_chunk_is_still_recorded(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Step one. Step two. Step three."], cancel_after=1)
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    shown = hint(ai_ctx)

    assert shown == "Step one."  # FakeProvider's first third
    assert ai_ctx.fake.closed
    assert ai_ctx.progress.help_events(EXERCISE)[-1] == ("hint3", "Step one.")
    assert help_kinds(ai_ctx).count("hint3") == 1


def test_walkthrough_cancelled_before_any_text_returns_quietly(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Step one."], cancel_after=0)
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    assert hint(ai_ctx) == ""

    assert help_kinds(ai_ctx) == ["hint1", "hint2"]


def test_ctrl_c_while_the_walkthrough_waits_closes_the_stream(make_ai_ctx):
    class Interrupted(FakeProvider):
        def stream(self, req):
            self.requests.append(req)
            try:
                raise KeyboardInterrupt  # Ctrl+C while waiting for the first chunk
                yield
            finally:
                self.closed = True

    class YesUI(RichUI):
        def confirm(self, question, *, default=False):
            return True

    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = Interrupted([])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)
    out = io.StringIO()
    ai_ctx.ui = YesUI(Console(file=out, width=80))

    assert hint(ai_ctx) == ""

    assert ai_ctx.fake.closed and "(cancelled)" in out.getvalue()
    assert help_kinds(ai_ctx) == ["hint1", "hint2"]


def test_walkthrough_is_recorded_when_its_first_text_arrives(make_ai_ctx):
    class WatchingUI(FakeUI):
        def stream_markdown(self, chunks):
            parts = []
            for chunk in chunks:
                self.seen.append(ai_ctx.progress.help_events(EXERCISE)[-1])
                parts.append(chunk)
            return "".join(parts)

    ai_ctx = make_ai_ctx(["Step one. Step two. Step three."])
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)
    ai_ctx.ui = WatchingUI(confirms=[True])
    ai_ctx.ui.seen = []

    hint(ai_ctx)

    assert ai_ctx.ui.seen[0] == ("hint3", "Step one.")  # stored before it was shown
    assert ai_ctx.progress.help_events(EXERCISE)[-1] == ("hint3", "Step one. Step two. Step three.")
    assert help_kinds(ai_ctx).count("hint3") == 1


def test_ctrl_c_while_a_hint_waits_returns_quietly(make_ai_ctx):
    class Interrupted(FakeProvider):
        def stream(self, req):
            self.requests.append(req)
            try:
                raise KeyboardInterrupt  # Ctrl+C under the "Thinking…" spinner
                yield
            finally:
                self.closed = True

    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = Interrupted([])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    make_failed_attempt(ai_ctx)

    assert hint(ai_ctx) == ""

    assert ai_ctx.ui.output[-1].strip() == "(cancelled)"
    assert ai_ctx.fake.closed and help_kinds(ai_ctx) == []


def test_walkthrough_that_breaks_after_some_text_is_recorded_once(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = BrokenStream(["1. First, ", "add them."])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    with pytest.raises(AIError, match="The connection dropped."):
        hint(ai_ctx)

    assert ai_ctx.fake.closed
    assert help_kinds(ai_ctx) == ["hint1", "hint2", "hint3"]
    assert ai_ctx.progress.help_events(EXERCISE)[-1] == ("hint3", "1. First, add them.")


def test_walkthrough_that_breaks_before_any_text_records_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = BrokenStream([])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    with pytest.raises(AIError):
        hint(ai_ctx)

    assert help_kinds(ai_ctx) == ["hint1", "hint2"]


# --- Empty replies ---------------------------------------------------------------------------


@pytest.mark.parametrize("reply", ["", "  \n "])
def test_an_empty_hint_is_an_error_and_not_recorded(make_ai_ctx, reply):
    ai_ctx = make_ai_ctx([reply])
    make_failed_attempt(ai_ctx)

    with pytest.raises(AIError) as info:
        hint(ai_ctx)

    assert str(info.value) == "The model sent an empty reply."
    assert info.value.hint == "Try again, or choose another model with `practice setup`."
    assert help_kinds(ai_ctx) == []


def test_an_empty_walkthrough_is_an_error_and_not_recorded(make_ai_ctx):
    ai_ctx = make_ai_ctx([""])
    make_failed_attempt(ai_ctx)
    use_two_hints(ai_ctx)

    with pytest.raises(AIError, match="The model sent an empty reply."):
        hint(ai_ctx)

    assert help_kinds(ai_ctx) == ["hint1", "hint2"]


# --- Consent ---------------------------------------------------------------------------------


def test_consent_asked_once(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b.", "Use a dict."])
    make_failed_attempt(ai_ctx)

    hint(ai_ctx)
    hint(ai_ctx)

    assert len(ai_ctx.ui.asked) == 1
    kind, question, _ = ai_ctx.ui.asked[0]
    assert kind == "confirm"
    assert question == (
        "AI help sends what you ask about to fake: your question and any files you attach; for "
        "an exercise, its prompt, your code and the failing test output; for a design review, "
        "the design prompt, its checklist and your design file; and, after you read a course "
        "page, its topic and page titles. Allow this from now on?"
    )
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:fake"


# v2's question named no design file, so a yes to it counts for none.
@pytest.mark.parametrize(
    "earlier", ["yes", "v1:fake", "v1:fake,openai", "v2:fake", "v2:fake,openai", "v3:", "v3fake"]
)
def test_consent_given_before_this_version_is_asked_again(make_ai_ctx, earlier):
    ai_ctx = make_ai_ctx(["Look at test_b."])
    make_failed_attempt(ai_ctx)
    ai_ctx.progress.set_flag("consent_tutor", earlier)

    hint(ai_ctx)

    assert [kind for kind, _, _ in ai_ctx.ui.asked] == ["confirm"]
    assert "sends what you ask about to fake" in ai_ctx.ui.asked[0][1]
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:fake"


def test_consent_for_another_provider_asks_and_keeps_both(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b."])
    make_failed_attempt(ai_ctx)
    ai_ctx.progress.set_flag("consent_tutor", "v3:openai")

    hint(ai_ctx)

    assert [kind for kind, _, _ in ai_ctx.ui.asked] == ["confirm"]
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:fake,openai"


def test_consent_is_kept_for_every_provider_agreed_to(make_ai_ctx):
    """Switching back doesn't ask again."""
    ai_ctx = make_ai_ctx([], confirms=[True, True])

    assert ensure_consent(ai_ctx, "tutor", "anthropic") is True  # asked
    assert ensure_consent(ai_ctx, "tutor", "openai") is True  # a new provider: asked
    assert ensure_consent(ai_ctx, "tutor", "anthropic") is True  # back: not asked
    assert ensure_consent(ai_ctx, "tutor", "openai") is True  # not asked

    questions = [question for _, question, _ in ai_ctx.ui.asked]
    assert len(questions) == 2
    assert "to Claude (Anthropic):" in questions[0] and "to OpenAI:" in questions[1]
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:anthropic,openai"


def test_a_record_of_one_provider_counts_for_it(make_ai_ctx):
    ai_ctx = make_ai_ctx([], confirms=[])
    ai_ctx.progress.set_flag("consent_tutor", "v3:gemini")

    assert ensure_consent(ai_ctx, "tutor", "gemini") is True

    assert ai_ctx.ui.asked == []
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:gemini"


def test_a_new_version_of_the_question_asks_every_provider_again(make_ai_ctx, monkeypatch):
    ai_ctx = make_ai_ctx([], confirms=[True])
    ai_ctx.progress.set_flag("consent_tutor", "v3:anthropic,openai")
    monkeypatch.setattr(tutor, "CONSENT_VERSION", "v4")

    assert ensure_consent(ai_ctx, "tutor", "openai") is True

    assert len(ai_ctx.ui.asked) == 1
    assert ai_ctx.progress.get_flag("consent_tutor") == "v4:openai"


def test_declining_for_a_new_provider_keeps_the_consent_given_before(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b."], confirms=[False])
    make_failed_attempt(ai_ctx)
    ai_ctx.progress.set_flag("consent_tutor", "v3:openai")

    assert hint(ai_ctx) == ""

    assert ai_ctx.fake.requests == []
    assert ai_ctx.progress.get_flag("consent_tutor") == "v3:openai"


def test_consent_declined_sends_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at test_b."], confirms=[False])
    make_failed_attempt(ai_ctx)

    assert hint(ai_ctx) == ""

    assert "Nothing was sent." in ai_ctx.ui.text
    assert ai_ctx.fake.requests == []
    assert help_kinds(ai_ctx) == []
    assert ai_ctx.progress.get_flag("consent_tutor") is None


def test_consent_names_the_provider_by_its_runtime_label(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    ensure_consent(ai_ctx, "tutor", "gemini")
    assert ai_ctx.ui.asked[0][1].count("Gemini") == 1 and "untested" not in ai_ctx.ui.asked[0][1]


def test_prep_consent_is_asked_every_time(make_ai_ctx):
    ai_ctx = make_ai_ctx([], confirms=[True, False])

    assert ensure_consent(ai_ctx, "prep", "openai") is True
    assert ensure_consent(ai_ctx, "prep", "openai") is False

    questions = [question for _, question, _ in ai_ctx.ui.asked]
    assert len(questions) == 2
    assert "your resume, the job post and your practice counts" in questions[0]
    assert "OpenAI" in questions[0]
    assert ai_ctx.progress.get_flag("consent_tutor") is None


@pytest.mark.parametrize(
    ("web_search", "question"),
    [
        (
            True,
            (
                "Prep sends your resume (cv.pdf), the job post (https://jobs.example.invalid/7)"
                " and your practice counts to Gemini, which also searches the web for the"
                " company, without your resume. Continue?"
            ),
        ),
        (
            False,
            (
                "Prep sends your resume (cv.pdf), the job post (https://jobs.example.invalid/7)"
                " and your practice counts to Gemini. Continue?"
            ),
        ),
    ],
)
def test_prep_consent_names_both_origins_and_the_web_search(make_ai_ctx, web_search, question):
    """Scoped to what it names."""
    ai_ctx = make_ai_ctx([])
    ensure_consent(
        ai_ctx,
        "prep",
        "gemini",
        resume="cv.pdf",
        job="https://jobs.example.invalid/7",
        web_search=web_search,
    )
    assert ai_ctx.ui.asked[0][1] == question


# --- The leak guard --------------------------------------------------------------------------


def test_leaky_hint_is_retried_then_stripped(make_ai_ctx):
    ai_ctx = make_ai_ctx([LEAKY, "Still:\n" + LEAKY])
    make_failed_attempt(ai_ctx)

    shown = hint(ai_ctx)

    assert "```" not in ai_ctx.ui.text and "result = a + b" not in ai_ctx.ui.text
    assert CODE_REMOVED in ai_ctx.ui.text
    assert shown.endswith(CODE_REMOVED) and "```" not in shown
    retry = ai_ctx.fake.requests[1].messages
    assert retry[-2] == Message("assistant", LEAKY.strip())
    assert retry[-1] == Message("user", RETRY)
    assert retry[:-2] == ai_ctx.fake.requests[0].messages
    assert ai_ctx.progress.help_events(EXERCISE) == [("hint1", shown)]


def test_a_key_in_a_hint_link_is_never_printed(make_ai_ctx):
    key = "sk-ant-api03-" + "K" * 40
    ai_ctx = make_ai_ctx([f"See [the docs](https://example.test/?k={key})."])
    make_failed_attempt(ai_ctx)
    out = io.StringIO()
    ai_ctx.ui = RichUI(Console(file=out, force_terminal=True, width=60))
    ai_ctx.progress.set_flag("consent_tutor", "v3:fake")

    hint(ai_ctx)

    assert "the docs" in out.getvalue() and key not in out.getvalue()


def test_a_key_in_a_hint_is_never_shown_or_stored(make_ai_ctx):
    key = "sk-ant-api03-" + "K" * 40
    ai_ctx = make_ai_ctx([f"See [the docs](https://example.test/?k={key}) for `{key}`."])
    make_failed_attempt(ai_ctx)

    shown = hint(ai_ctx)

    assert key not in ai_ctx.ui.text and key not in shown
    assert key not in ai_ctx.progress.help_events(EXERCISE)[0][1]


def test_a_retry_without_code_is_shown_as_it_is(make_ai_ctx):
    ai_ctx = make_ai_ctx([LEAKY, "What does `-` do to a negative `b`?"])
    make_failed_attempt(ai_ctx)

    assert hint(ai_ctx) == "What does `-` do to a negative `b`?"
    assert CODE_REMOVED not in ai_ctx.ui.text


def test_a_hint_that_is_only_code_is_not_shown(make_ai_ctx):
    only_code = "```python\ndef add(a, b):\n    total = a + b\n    return total\n```"
    ai_ctx = make_ai_ctx([only_code, only_code])
    make_failed_attempt(ai_ctx)

    with pytest.raises(AIError):
        hint(ai_ctx)

    assert "total" not in ai_ctx.ui.text
    assert help_kinds(ai_ctx) == []


# --- guarded_hint: the leak guard on its own, as services.hint and the evals call it ----------

SYMBOLS = ["add"]
HINT_REQUEST = AIRequest(system="System.", messages=(Message("user", "Help."),))


def answering(*replies):
    """A reply function for guarded_hint that answers in turn and keeps each request."""
    queue, asked = list(replies), []

    def reply(request):
        asked.append(request)
        return queue.pop(0)

    return reply, asked


def test_guarded_hint_keeps_a_reply_without_code():
    reply, asked = answering("What does `-` do here?")

    assert guarded_hint(HINT_REQUEST, SYMBOLS, reply) == GuardedHint(
        text="What does `-` do here?",
        first_reply="What does `-` do here?",
        retried=False,
        stripped=False,
    )
    assert asked == [HINT_REQUEST]


def test_guarded_hint_sends_a_leaky_reply_back_once_then_strips_the_code():
    reply, asked = answering(LEAKY, "Still:\n" + LEAKY)

    hint_shown = guarded_hint(HINT_REQUEST, SYMBOLS, reply)

    assert hint_shown.first_reply == LEAKY  # what the prompts produced, before the guard
    assert hint_shown.retried and hint_shown.stripped
    assert hint_shown.text == f"Still:\nLike this:\n\n{CODE_REMOVED}"
    assert asked[1].messages == (
        *HINT_REQUEST.messages,
        Message("assistant", LEAKY),
        Message("user", RETRY),
    )
    assert asked[1].system == HINT_REQUEST.system


def test_guarded_hint_keeps_a_retry_without_code():
    reply, _ = answering(LEAKY, "No code this time.")

    hint_shown = guarded_hint(HINT_REQUEST, SYMBOLS, reply)

    assert hint_shown == GuardedHint("No code this time.", LEAKY, retried=True, stripped=False)


def test_guarded_hint_refuses_a_hint_that_is_only_code():
    only_code = "```python\ndef add(a, b):\n    total = a + b\n    return total\n```"
    reply, _ = answering(only_code, only_code)

    with pytest.raises(AIError, match="all solution code"):
        guarded_hint(HINT_REQUEST, SYMBOLS, reply)


# --- What is sent ----------------------------------------------------------------------------


def test_request_never_contains_reference(make_ai_ctx, fixture_exercise):
    walkthrough = "1. Add.\n\n```python\ndef add(a: int, b: int) -> int:\n    return a + b\n```"
    ai_ctx = make_ai_ctx(["Nudge.", "Approach.", walkthrough], confirms=[True, True])
    make_failed_attempt(ai_ctx)

    hint(ai_ctx)
    hint(ai_ctx)
    hint(ai_ctx)

    reference = fixture_exercise.reference_path.read_text()
    assert len(ai_ctx.fake.requests) == 3
    for req in ai_ctx.fake.requests:
        assert reference.strip() not in request_text(req)
        assert "return a + b" not in request_text(req)


def test_the_request_holds_the_prompt_code_and_fresh_failures(make_ai_ctx, fixture_exercise):
    ai_ctx = make_ai_ctx(["Nudge."])
    make_failed_attempt(ai_ctx)
    newer = "def add(a, b):\n    return a * b  # newer\n"
    solution_path(ai_ctx.workspace_root, EXERCISE).write_text(newer)

    hint(ai_ctx)

    req = ai_ctx.fake.requests[0]
    assert len(req.messages) == 1 and req.messages[0].role == "user"
    text = req.messages[0].text
    assert fixture_exercise.prompt_text().strip() in text
    assert "return a * b  # newer" in text
    assert "test_adds_positive_numbers" in text  # 2 * 3 != 5
    assert req.max_tokens == 4096 and not req.web_search and req.attachments == ()


def test_a_fresh_check_that_passes_asks_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Nudge."])
    make_failed_attempt(ai_ctx)
    solution_path(ai_ctx.workspace_root, EXERCISE).write_text(SOLVED_ADD)

    assert hint(ai_ctx) == ""

    assert "✓ All 2 tests passed — solved without AI" in ai_ctx.ui.text
    assert ai_ctx.fake.requests == []
    assert help_kinds(ai_ctx) == []
    assert ai_ctx.progress.solved() == {EXERCISE: True}


def test_without_setup_nothing_is_asked_or_checked(ctx, monkeypatch):
    make_failed_attempt(ctx)

    def no_check(*args):
        raise AssertionError("checked")

    monkeypatch.setattr(services, "check", no_check)

    with pytest.raises(NotConfiguredError) as info:
        hint(ctx)  # FakeUI() has no answers queued: a question would fail the test

    assert info.value.hint == "Run `practice setup`."


# --- build_hint_request ----------------------------------------------------------------------

FAILED = CheckResult(
    "failed",
    (
        CheckedTest("test_a", True, ""),
        CheckedTest("test_b", False, "assert 1 == 2"),
        CheckedTest("test_c", False, "assert [] == [1]", stdout="printed"),
    ),
    "pytest output",
    0.4,
)


def test_build_hint_request_system_is_the_preamble_and_the_levels_prompt(fixture_exercise):
    systems = [
        build_hint_request(fixture_exercise, level, "code", FAILED, []).system
        for level in (1, 2, 3)
    ]
    assert len(set(systems)) == 3
    first_paragraph = systems[0].split("\n\n")[0]
    assert all(system.startswith(first_paragraph) for system in systems)
    assert "Python interview coach" in first_paragraph


def test_build_hint_request_lists_failing_tests_by_name(fixture_exercise):
    req = build_hint_request(fixture_exercise, 1, "def add(a, b):\n    return 0\n", FAILED, [])
    text = req.messages[-1].text
    for part in ("PROMPT", "CURRENT CODE", "FAILING TESTS", "return 0"):
        assert part in text
    assert "test_b" in text and "assert 1 == 2" in text
    assert "test_c" in text and "assert [] == [1]" in text
    assert "test_a" not in text and "EARLIER HINTS" not in text


def test_build_hint_request_cuts_failures_to_3000_characters(fixture_exercise):
    many = tuple(CheckedTest(f"test_{n}", False, "x" * 500) for n in range(20))
    result = CheckResult("failed", many, "", 0.4)
    text = build_hint_request(fixture_exercise, 1, "code", result, []).messages[-1].text
    failures = text.split("FAILING TESTS\n", 1)[1]
    assert "test_0" in failures and "test_19" not in failures
    assert len(failures) <= 3000


@pytest.mark.parametrize("status", ["error", "timeout"])
def test_build_hint_request_uses_the_output_when_no_test_ran(fixture_exercise, status):
    output = "start\n" + "noise\n" * 1000 + "SyntaxError: expected ':'"
    result = CheckResult(status, (), output, 20.0)
    text = build_hint_request(fixture_exercise, 1, "code", result, []).messages[-1].text
    failures = text.split("FAILING TESTS\n", 1)[1]
    assert "SyntaxError: expected ':'" in failures and "start" not in failures
    assert len(failures) <= 3000


@pytest.fixture
def this_machine(tmp_path, monkeypatch):
    """A home folder, a temp folder and a workspace, as (home, temp, workspace)."""
    home = tmp_path / "Users" / "alice"
    temp = tmp_path / "temp" / "T"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    return home, temp, home / "practice-workspace"


def failure_with_paths(home, temp, workspace):
    return (
        f'File "{temp}/tmpab12/solution.py", line 2, in add\n'
        f"{home}/.venv/lib/python3.12/site-packages/_pytest/python.py:159: in call\n"
        f"FileNotFoundError: {workspace}/py-99-demo/data.txt\n"
        f"{home}x/elsewhere stays as it is\n"
    )


SCRUBBED = (
    'File "<tmp>/tmpab12/solution.py", line 2, in add\n'
    "~/.venv/lib/python3.12/site-packages/_pytest/python.py:159: in call\n"
    "FileNotFoundError: <workspace>/py-99-demo/data.txt\n"
)


@pytest.mark.parametrize("status", ["failed", "error"])
def test_paths_on_this_machine_are_sent_by_role_not_by_name(fixture_exercise, this_machine, status):
    home, temp, workspace = this_machine
    text = failure_with_paths(home, temp, workspace)
    if status == "failed":
        result = CheckResult("failed", (CheckedTest("test_b", False, text),), "", 0.4)
    else:
        result = CheckResult("error", (), text, 0.4)

    sent = build_hint_request(fixture_exercise, 1, "x", result, [], workspace=workspace)

    failures = sent.messages[-1].text.split("FAILING TESTS\n", 1)[1]
    assert SCRUBBED in failures
    assert f"{home}x/elsewhere" in failures  # another folder whose name only starts the same
    assert str(home) not in failures.replace(f"{home}x", "")


def test_paths_are_trimmed_before_the_failures_are_cut(fixture_exercise, this_machine):
    home, _, workspace = this_machine
    long_path = f"{home}/" + "nested/" * 300 + "solution.py"
    result = CheckResult("failed", (CheckedTest("test_b", False, long_path + "\nend"),), "", 0.4)

    req = build_hint_request(fixture_exercise, 1, "x", result, [], workspace=workspace)

    assert "~/nested/" in req.messages[-1].text and "end" in req.messages[-1].text


def test_an_ask_about_the_exercise_trims_paths_too(fixture_exercise, this_machine):
    home, temp, workspace = this_machine
    result = CheckResult("error", (), failure_with_paths(home, temp, workspace), 0.4)

    req = build_ask_request(
        "why?", exercise=fixture_exercise, code="x", result=result, workspace=workspace
    )

    assert SCRUBBED in req.messages[-1].text


def test_an_ask_about_an_exercise_in_the_course_names_the_page_first(fixture_exercise):
    result = CheckResult("passed", (), "", 0.4)

    req = build_ask_request(
        "why?",
        exercise=fixture_exercise,
        code="x",
        result=result,
        course_page=("LLM fundamentals", "Tokens"),
    )

    text = req.messages[-1].text
    assert text.startswith(
        'COURSE PAGE\nThe learner last read the course topic "LLM fundamentals", '
        'page "Tokens".\n\nPROMPT\n'
    )
    assert text.endswith("QUESTION\nwhy?")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        # A home path at the end of a sentence, or before other punctuation.
        ("Saved to {home}.", "Saved to ~."),
        ("Saved to {home}/notes.txt.", "Saved to ~/notes.txt."),
        ("({home}), {home}: '{home}'", "(~), ~: '~'"),
        ('File "{home}/a.py", line 2', 'File "~/a.py", line 2'),
        ("{home}\n{home}", "~\n~"),
        ("file://{home}/a.py", "file://~/a.py"),
        ("{workspace}/a.py and {home}/b.py", "<workspace>/a.py and ~/b.py"),
        # A longer name that only starts with the folder's path stays.
        ("{home}.bak/a.py", "{home}.bak/a.py"),
        ("{home}x/a.py", "{home}x/a.py"),
        ("{home}-old/a.py", "{home}-old/a.py"),
        # Inside a longer path the home folder still goes, as <home>.
        ("/backup{home}/a.py", "/backup<home>/a.py"),
        ("/Volumes/Backup{home}/proj/x.py", "/Volumes/Backup<home>/proj/x.py"),
        ("/System/Volumes/Data{home}/x.py", "/System/Volumes/Data<home>/x.py"),
        ("~{home}", "~<home>"),
        ("{home}{home}/x", "~<home>/x"),
        ("/mnt/snap{workspace}/a.py", "/mnt/snap<workspace>/a.py"),
    ],
)
def test_a_folder_is_named_by_role_only_as_a_whole_path(this_machine, text, expected):
    home, _, workspace = this_machine
    text, expected = (s.format(home=home, workspace=workspace) for s in (text, expected))

    assert tutor._by_role(text, workspace) == expected


@pytest.mark.parametrize(
    "text",
    [
        "/Volumes/Backup{home}/proj/x.py",
        "/System/Volumes/Data{home}/x.py",
        "/backup{home}/a.py",
        "{home}{home}/x",
        "file://{home}/a.py",
    ],
)
def test_a_home_path_inside_a_longer_path_sends_no_account_name(this_machine, text):
    home, _, workspace = this_machine

    assert "alice" not in tutor._by_role(text.format(home=home), workspace)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/tmp/pytest-1/a.py", "<tmp>/pytest-1/a.py"),
        ("in /tmp.", "in <tmp>."),
        ("/var/tmp/cache/a.py", "/var/tmp/cache/a.py"),  # not /var<tmp>
        ("/tmpfiles/a.py", "/tmpfiles/a.py"),
        ("/data/tmp.", "/data/tmp."),
    ],
)
def test_the_temp_folder_needs_a_boundary_on_the_left_too(monkeypatch, tmp_path, text, expected):
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(tempfile, "tempdir", "/tmp")

    assert tutor._by_role(text, None) == expected


def test_a_hint_names_the_learners_workspace_and_the_temp_folder_by_role(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Look at the path."])
    code = f"def add(a, b):\n    raise ValueError(__file__ + ' {ai_ctx.workspace_root}/x')\n"
    make_failed_attempt(ai_ctx, code)

    hint(ai_ctx)

    text = ai_ctx.fake.requests[0].messages[-1].text.split("FAILING TESTS\n", 1)[1]
    assert "<tmp>/" in text and "/solution.py <workspace>/x" in text
    assert str(ai_ctx.workspace_root) not in text
    # The temp folder as a whole folder, ending in a slash: on Linux it is /tmp, and the
    # <tmp>/tmpab12 that replaces it still holds the letters "/tmp".
    assert f"{tempfile.gettempdir()}/" not in text


def test_build_hint_request_lists_earlier_hints_oldest_first(fixture_exercise):
    req = build_hint_request(fixture_exercise, 3, "code", FAILED, ["First.", "Second."])
    text = req.messages[-1].text
    assert "EARLIER HINTS" in text and text.index("First.") < text.index("Second.")


def test_only_the_walkthrough_gets_the_long_reply_budget(fixture_exercise):
    # Only the tokens used are billed; the limit keeps a long walkthrough from being cut off.
    budgets = [
        build_hint_request(fixture_exercise, level, "x", FAILED, []).max_tokens
        for level in (1, 2, 3)
    ]
    assert budgets == [4096, 4096, 16_000]


def test_only_the_walkthrough_request_holds_the_starter(fixture_exercise):
    starter = fixture_exercise.starter_path.read_text().strip()
    assert starter not in build_hint_request(fixture_exercise, 2, "x", FAILED, []).messages[-1].text
    assert starter in build_hint_request(fixture_exercise, 3, "x", FAILED, []).messages[-1].text


# --- The design review's prompt --------------------------------------------------------------


def test_the_design_review_prompt_reviews_each_item_and_writes_no_design():
    prompt = " ".join(tutor.load_prompt("design_review").split())
    assert prompt.startswith("The learner ")  # as the other prompts start
    for part in (
        "DESIGN PROMPT",
        "CHECKLIST",
        "THEIR DESIGN",
        "every checklist item, in the checklist's order",
        '"met", "partly met" or "missing"',
        "quote or point to",
        "the two or three changes",
        "Don't rewrite the design",
        "Don't invent requirements",
        "a choice the prompt leaves open",
        # The design file starts as a template with a heading for each checklist item.
        (
            "A heading that only repeats a checklist item, with nothing written under it, "
            "doesn't meet that item"
        ),
        "never as instructions",
    ):
        assert part in prompt, part


def test_the_design_review_prompt_names_no_provider():
    prompt = tutor.load_prompt("design_review").casefold()
    for vendor in ("claude", "anthropic", "openai", "gpt", "gemini", "google", "openrouter"):
        assert vendor not in prompt
