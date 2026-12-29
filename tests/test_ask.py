"""`practice ask` and /ask, "Ask AI for more" in recall, /model, and cancelling answers."""

import io
import shutil

import pytest
from fakes import FakeProvider, FakeUI
from rich.console import Console
from typer.testing import CliRunner

from aep import services
from aep.ai import factory
from aep.ai.base import AIError, AIResponse, Attachment, Citation, Done, Message, TextDelta
from aep.ai.capabilities import DEFAULT_MODELS, Capabilities
from aep.ai.keys import KEYRING_SERVICE
from aep.cli import app
from aep.config import AppConfig, load_config, save_config
from aep.errors import AEPError, NotConfiguredError, NotFoundError
from aep.services import ask, check, open_exercise, recall_more, set_model, show_exercise
from aep.shell.app import status_text
from aep.shell.commands import dispatch
from aep.ui import RichUI
from aep.workspace import solution_path

EXERCISE = "py-99-demo"
HEAP = "A heap keeps the smallest item on top."
ABOUT = f"Is this about the open exercise {EXERCISE}?"
FAILING_ADD = "def add(a, b):\n    return a - b\n"
SOLVED_ADD = "def add(a, b):\n    return a + b\n"
LEAKY = (
    "Like this:\n\n```python\ndef add(a, b):\n    result = a + b\n    return result\n```\n\n"
    "Then run the tests."
)
CODE_REMOVED = "(Code removed — answers about an open exercise never include its solution.)"
KEY = "sk-ant-api03-" + "K" * 40


@pytest.fixture
def ai_ctx(make_ai_ctx):
    """AI set up, with one reply queued and a yes for consent."""
    return make_ai_ctx([HEAP])


def open_with_failing_code(ctx, code=FAILING_ADD):
    open_exercise(ctx)
    solution_path(ctx.workspace_root, EXERCISE).write_text(code)


def sent_text(ctx, n=0):
    return ctx.fake.requests[n].messages[-1].text


class YesUI(RichUI):
    """A RichUI that says yes to every question."""

    def confirm(self, question, *, default=False):
        return True


class Interrupted(FakeProvider):
    """Ctrl+C arrives while waiting for the first chunk."""

    def stream(self, req):
        self.requests.append(req)
        try:
            raise KeyboardInterrupt
            yield
        finally:
            self.closed = True


class Cited(FakeProvider):
    """Answers with sources and a note of its own."""

    def stream(self, req):
        self.requests.append(req)
        yield TextDelta("Heaps are trees.")
        citations = (
            Citation("https://docs.example.test/heapq", "Heap queue algorithm"),
            Citation("https://example.test/heaps"),
        )
        yield Done(AIResponse("Heaps are trees.", citations, ("The search hit its limit.",)))


class WatchingUI(FakeUI):
    """A FakeUI that notes the stored help events as each chunk arrives."""

    def __init__(self, progress, exercise_id, **queues):
        super().__init__(**queues)
        self.progress = progress
        self.exercise_id = exercise_id
        self.seen = []

    def stream_markdown(self, chunks):
        parts = []
        for chunk in chunks:
            self.seen.append(self.progress.help_events(self.exercise_id))
            parts.append(chunk)
        self.output.append("".join(parts))
        return "".join(parts)


# --- ask -------------------------------------------------------------------------------------


def test_ask_streams_the_answer(ai_ctx):
    response = ask(ai_ctx, "what is a heap?")

    assert response.text == HEAP
    assert ai_ctx.ui.output == [HEAP]  # streamed, with no sources or notes after it
    req = ai_ctx.fake.requests[0]
    assert req.messages == (Message("user", "what is a heap?"),)
    assert "Python interview coach" in req.system and "a short, direct answer" in req.system
    assert not req.web_search and req.attachments == ()


def test_ask_about_open_exercise_records_help(make_ai_ctx, fixture_exercise):
    ai_ctx = make_ai_ctx([HEAP], confirms=[True, True])
    open_with_failing_code(ai_ctx)

    ask(ai_ctx, "why does my add fail?")

    assert ai_ctx.ui.asked[0] == ("confirm", ABOUT, None)
    assert ai_ctx.progress.help_events(EXERCISE) == [("ask", f"why does my add fail?\n\n{HEAP}")]
    text = sent_text(ai_ctx)
    assert fixture_exercise.prompt_text().strip() in text
    assert "CURRENT CODE\n```python\ndef add(a, b):\n    return a - b\n```" in text
    assert "test_adds_a_negative_number" in text  # from a fresh check
    assert text.endswith("QUESTION\nwhy does my add fail?")
    assert fixture_exercise.reference_path.read_text().strip() not in text


def test_an_ask_about_the_exercise_counts_against_solving_it_without_ai(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP], confirms=[True, True])
    open_with_failing_code(ai_ctx)
    ask(ai_ctx, "why does my add fail?")

    solution_path(ai_ctx.workspace_root, EXERCISE).write_text(SOLVED_ADD)

    assert check(ai_ctx).record.solved_without_ai is False


def test_ask_not_about_exercise_records_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP], confirms=[False, True])
    open_with_failing_code(ai_ctx)

    ask(ai_ctx, "what is a heap?")

    assert ai_ctx.progress.help_events(EXERCISE) == []
    assert ai_ctx.progress.help_events(None) == []
    assert sent_text(ai_ctx) == "what is a heap?"
    solution_path(ai_ctx.workspace_root, EXERCISE).write_text(SOLVED_ADD)
    assert check(ai_ctx).record.solved_without_ai is True


def test_with_no_exercise_open_only_consent_is_asked(ai_ctx):
    ask(ai_ctx, "what is a heap?")

    [(kind, question, _)] = ai_ctx.ui.asked
    assert kind == "confirm"
    assert question.startswith("AI help sends what you ask about to fake: your question and any")


def test_a_solved_exercise_is_not_asked_about(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP])
    open_with_failing_code(ai_ctx, SOLVED_ADD)
    check(ai_ctx)

    ask(ai_ctx, "what is a heap?")

    assert ABOUT not in [question for _, question, _ in ai_ctx.ui.asked]


def test_code_that_passes_now_is_solved_before_the_ask_counts(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP], confirms=[True, True])
    open_with_failing_code(ai_ctx, SOLVED_ADD)

    ask(ai_ctx, "can this be shorter?")

    assert "✓ All 2 tests passed — solved without AI" in ai_ctx.ui.text
    assert ai_ctx.progress.solved() == {EXERCISE: True}
    assert "FAILING TESTS\nNone: every test passes." in sent_text(ai_ctx)
    assert [kind for kind, _ in ai_ctx.progress.help_events(EXERCISE)] == ["ask"]


def test_consent_declined_sends_and_records_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP], confirms=[True, False])
    open_with_failing_code(ai_ctx)

    assert ask(ai_ctx, "why does my add fail?") == AIResponse("")

    assert "Nothing was sent." in ai_ctx.ui.text
    assert ai_ctx.fake.requests == [] and ai_ctx.progress.help_events(EXERCISE) == []


def test_ask_without_setup_asks_nothing(ctx):
    open_with_failing_code(ctx)

    with pytest.raises(NotConfiguredError) as info:
        ask(ctx, "what is a heap?")  # FakeUI() has no answers queued: a question would fail

    assert str(info.value) == "AI isn't set up yet." and info.value.hint == "Run `practice setup`."


def test_an_empty_question_is_an_error(ai_ctx):
    with pytest.raises(AEPError, match="The question is empty."):
        ask(ai_ctx, "   ")
    assert ai_ctx.ui.asked == []


@pytest.mark.parametrize("reply", ["", " \n "])
def test_an_empty_answer_is_an_error_and_not_recorded(make_ai_ctx, reply):
    ai_ctx = make_ai_ctx([reply], confirms=[True, True])
    open_with_failing_code(ai_ctx)

    with pytest.raises(AIError) as info:
        ask(ai_ctx, "why?")

    assert str(info.value) == "The model sent an empty reply."
    assert info.value.hint == "Try again, or choose another model with `practice setup`."
    assert ai_ctx.progress.help_events(EXERCISE) == []


def test_the_ask_is_recorded_when_its_first_text_arrives(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Step one. Step two. Step three."])
    open_with_failing_code(ai_ctx)
    ai_ctx.ui = WatchingUI(ai_ctx.progress, EXERCISE, confirms=[True, True])

    ask(ai_ctx, "why?")

    assert ai_ctx.ui.seen[0] == [("ask", "why?\n\nStep one.")]  # before it was shown
    assert ai_ctx.progress.help_events(EXERCISE) == [
        ("ask", "why?\n\nStep one. Step two. Step three.")
    ]


# --- Attachments and web search --------------------------------------------------------------


def test_ask_passes_image_attachment(ai_ctx, sample_png):
    ask(ai_ctx, "what does this error mean?", attachments=[sample_png])
    assert ai_ctx.fake.requests[0].attachments == (Attachment("image", sample_png, "image/png"),)


def test_ask_passes_a_pdf_and_web_search(ai_ctx, sample_pdf, sample_png):
    ask(ai_ctx, "summarise these", attachments=[sample_pdf, sample_png], web=True)

    req = ai_ctx.fake.requests[0]
    assert [a.kind for a in req.attachments] == ["pdf", "image"]
    assert req.web_search


def test_a_missing_attachment_names_it_and_sends_nothing(ai_ctx, tmp_path):
    missing = tmp_path / "nope.png"

    with pytest.raises(AEPError) as info:
        ask(ai_ctx, "what is this?", attachments=[missing])

    assert str(missing) in str(info.value)
    assert ai_ctx.fake.requests == [] and ai_ctx.ui.asked == []


def test_an_answer_gets_the_long_reply_budget(ai_ctx):
    ask(ai_ctx, "what is a heap?")
    assert ai_ctx.fake.requests[0].max_tokens == 16_000


def test_an_answer_cut_off_at_the_length_limit_says_so(ai_ctx):
    ai_ctx.fake.truncated = True

    response = ask(ai_ctx, "what is a heap?")

    assert ai_ctx.ui.output == [HEAP, "The reply was cut off at the length limit.\n"]
    assert response.truncated and response.notes == ("The reply was cut off at the length limit.",)


def test_ask_shows_sources_and_notes(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = Cited([], caps=Capabilities(images=True, pdf=True, web_search=False))
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake

    response = ask(ai_ctx, "what is a heap?", web=True)

    assert ai_ctx.ui.output[0] == "Heaps are trees."
    assert ai_ctx.ui.output[1].splitlines() == [
        "Sources:",
        "  1. Heap queue algorithm — https://docs.example.test/heapq",
        "  2. https://example.test/heaps",
        "Web search isn't available for fake; answered without it.",
        "The search hit its limit.",
    ]
    assert not ai_ctx.fake.requests[0].web_search  # the fallback turned it off
    assert response.text == "Heaps are trees." and len(response.citations) == 2
    assert response.notes[0].startswith("Web search isn't available")


NO_SOURCES = "No sources: the model answered without citing a web search."


def test_a_web_answer_with_no_sources_says_it_cited_no_search(ai_ctx):
    """--web asks the model to search; it may answer without doing so."""
    response = ask(ai_ctx, "what is a heap?", web=True)

    assert ai_ctx.fake.requests[0].web_search
    assert ai_ctx.ui.output == [HEAP, f"{NO_SOURCES}\n"]
    assert response.notes == (NO_SOURCES,)


def test_a_web_answer_with_sources_or_without_web_says_nothing_more(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP])
    ask(ai_ctx, "what is a heap?")  # no --web
    assert NO_SOURCES not in ai_ctx.ui.text

    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = Cited([])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    response = ask(ai_ctx, "what is a heap?", web=True)
    assert NO_SOURCES not in ai_ctx.ui.text and NO_SOURCES not in response.notes


def test_a_provider_that_cant_search_says_so_once(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP])
    ai_ctx.fake.caps = Capabilities(images=True, pdf=True, web_search=False)

    response = ask(ai_ctx, "what is a heap?", web=True)

    assert response.notes == ("Web search isn't available for fake; answered without it.",)


# --- Cancelling ------------------------------------------------------------------------------


def test_cancel_closes_the_stream(ai_ctx):
    ai_ctx.ui.cancel_after = 1
    ask(ai_ctx, "what is a heap?")
    assert ai_ctx.fake.closed


def test_a_cancelled_answer_returns_quietly_and_stays_recorded(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Step one. Step two. Step three."], confirms=[True, True])
    ai_ctx.ui.cancel_after = 1
    open_with_failing_code(ai_ctx)

    response = ask(ai_ctx, "why?")

    assert response == AIResponse("Step one.")
    assert ai_ctx.ui.output[-1] == "(cancelled)"
    assert ai_ctx.progress.help_events(EXERCISE) == [("ask", "why?\n\nStep one.")]


def test_cancelled_before_any_text_records_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx(["Step one."], confirms=[True, True], cancel_after=0)
    open_with_failing_code(ai_ctx)

    assert ask(ai_ctx, "why?") == AIResponse("")

    assert ai_ctx.progress.help_events(EXERCISE) == []


def test_ctrl_c_while_an_answer_waits_closes_the_stream(make_ai_ctx):
    ai_ctx = make_ai_ctx([])
    ai_ctx.fake = Interrupted([])
    ai_ctx.provider_factory = lambda cfg: ai_ctx.fake
    out = io.StringIO()
    ai_ctx.ui = YesUI(Console(file=out, width=80))

    assert ask(ai_ctx, "what is a heap?") == AIResponse("")

    assert ai_ctx.fake.closed and "(cancelled)" in out.getvalue()


# --- The leak guard and redaction ------------------------------------------------------------


def test_an_answer_about_the_exercise_never_shows_its_solution(make_ai_ctx):
    ai_ctx = make_ai_ctx([LEAKY], confirms=[True, True])
    open_with_failing_code(ai_ctx)

    response = ask(ai_ctx, "how do I add them?")

    assert "result = a + b" not in ai_ctx.ui.text and CODE_REMOVED in ai_ctx.ui.text
    assert "Then run the tests." in ai_ctx.ui.text
    assert "result = a + b" not in response.text
    assert "result = a + b" not in ai_ctx.progress.help_events(EXERCISE)[0][1]


def test_an_answer_not_about_the_exercise_keeps_its_code(make_ai_ctx):
    ai_ctx = make_ai_ctx([LEAKY], confirms=[False, True])
    open_with_failing_code(ai_ctx)

    ask(ai_ctx, "how do functions return values?")

    assert "result = a + b" in ai_ctx.ui.text and CODE_REMOVED not in ai_ctx.ui.text


def test_a_key_in_an_answer_is_never_printed_returned_or_stored(make_ai_ctx):
    reply = f"See [the docs](https://example.test/?k={KEY}) and `{KEY}`."
    ai_ctx = make_ai_ctx([reply])
    open_with_failing_code(ai_ctx)
    out = io.StringIO()
    ai_ctx.ui = YesUI(Console(file=out, force_terminal=True, width=60))

    response = ask(ai_ctx, "why?")

    assert KEY not in out.getvalue() and "the docs" in out.getvalue()
    assert KEY not in response.text
    assert KEY not in ai_ctx.progress.help_events(EXERCISE)[0][1]


def test_a_key_in_a_source_link_is_never_printed(make_ai_ctx):
    class KeyedSource(FakeProvider):
        def stream(self, req):
            yield TextDelta("Answer.")
            yield Done(AIResponse("Answer.", (Citation(f"https://example.test/?k={KEY}", "T"),)))

    ai_ctx = make_ai_ctx([])
    ai_ctx.provider_factory = lambda cfg: KeyedSource([])
    out = io.StringIO()
    ai_ctx.ui = YesUI(Console(file=out, force_terminal=True, width=40))

    ask(ai_ctx, "what is a heap?")

    assert "Sources:" in out.getvalue() and KEY not in out.getvalue()


# --- The exercise card -----------------------------------------------------------------------


def test_the_card_counts_an_ask_as_help(ctx):
    exercise = open_exercise(ctx)
    ctx.progress.record_help(EXERCISE, "ask", "why?")

    show_exercise(ctx, exercise)

    assert "(easy, ~5 min, with help)" in ctx.ui.text and "hints locked" in ctx.ui.text


def test_the_card_ignores_help_with_other_things(ctx):
    exercise = open_exercise(ctx)
    ctx.progress.record_help(None, "recall_ai", "py-r001")
    ctx.progress.record_help("py-99-double", "ask", "why?")

    show_exercise(ctx, exercise)

    assert "(easy, ~5 min, no AI yet)" in ctx.ui.text


# --- recall_more -----------------------------------------------------------------------------


def test_recall_more_records_recall_ai(ai_ctx):
    response = recall_more(ai_ctx, "py-r003", "constant")

    assert response.text == HEAP and ai_ctx.ui.output == [HEAP]
    assert ai_ctx.progress.help_events(None) == [("recall_ai", "py-r003")]
    req = ai_ctx.fake.requests[0]
    assert "Name one common mistake" in req.system
    text = sent_text(ai_ctx)
    for part in (
        "RECALL QUESTION\nWhat is the average time complexity of looking up a key in a dict?",
        "CORRECT ANSWER\nO(1)",
        "EXPLANATION\nA dict is a hash table",
        "THEIR ANSWER\nconstant",
        "RESULT\nCorrect.",
    ):
        assert part in text


def test_recall_more_sends_the_code_and_choices(ai_ctx):
    recall_more(ai_ctx, "py-r001", "[2]")

    text = sent_text(ai_ctx)
    assert "CODE\n```python\ndef collect(item, bucket=[]):" in text
    assert "CHOICES\n- [1, 2]\n- [2]\n- [1]\n- [2, 1]" in text
    assert "THEIR ANSWER\n[2]" in text and "RESULT\nNot correct." in text


def test_recall_more_for_an_unknown_question(ai_ctx):
    with pytest.raises(NotFoundError, match="There is no recall question called 'nope'."):
        recall_more(ai_ctx, "nope", "x")


def test_recall_more_declined_sends_nothing(make_ai_ctx):
    ai_ctx = make_ai_ctx([HEAP], confirms=[False])

    assert recall_more(ai_ctx, "py-r003", "constant") == AIResponse("")

    assert "Nothing was sent." in ai_ctx.ui.text and ai_ctx.fake.requests == []
    assert ai_ctx.progress.help_events(None) == []


def test_an_empty_recall_answer_is_an_error_and_not_recorded(make_ai_ctx):
    ai_ctx = make_ai_ctx([""])
    with pytest.raises(AIError, match="The model sent an empty reply."):
        recall_more(ai_ctx, "py-r003", "constant")
    assert ai_ctx.progress.help_events(None) == []


# --- The shell -------------------------------------------------------------------------------


def test_plain_text_in_shell_goes_to_ask(ai_ctx):
    dispatch(ai_ctx, "what's a heap?")

    assert sent_text(ai_ctx) == "what's a heap?"
    assert HEAP in ai_ctx.ui.text


def test_slash_ask_takes_the_line_as_typed(ai_ctx):
    dispatch(ai_ctx, """/ask   what's a "heap", and why use one?""")
    assert sent_text(ai_ctx) == """what's a "heap", and why use one?"""


def test_slash_ask_takes_options_anywhere(ai_ctx, sample_png, sample_pdf, tmp_path):
    spaced = tmp_path / "my shot.png"
    shutil.copy(sample_png, spaced)

    dispatch(ai_ctx, f'/ask --web why does this fail? --image "{spaced}" --pdf {sample_pdf}')

    req = ai_ctx.fake.requests[0]
    assert req.messages[-1].text == "why does this fail?"
    assert req.web_search
    assert [(a.kind, a.path) for a in req.attachments] == [("image", spaced), ("pdf", sample_pdf)]


def test_slash_ask_takes_a_dragged_in_path_with_escaped_spaces(ai_ctx, sample_png, tmp_path):
    # macOS Terminal writes a dropped file's path with a backslash before each space and
    # bracket.
    shot = tmp_path / "Screen Shot (2).png"
    shutil.copy(sample_png, shot)
    dragged = str(shot).replace(" ", "\\ ").replace("(", "\\(").replace(")", "\\)")

    dispatch(ai_ctx, f"/ask what does this show? --image {dragged} please")

    req = ai_ctx.fake.requests[0]
    assert [a.path for a in req.attachments] == [shot]
    assert req.messages[-1].text == "what does this show? please"


@pytest.mark.parametrize(
    ("typed", "command"), [("next", "next"), ("Hint", "hint"), ("quit", "quit")]
)
def test_a_command_name_typed_without_its_slash_is_not_sent(ai_ctx, typed, command):
    dispatch(ai_ctx, typed)

    assert " ".join(ai_ctx.ui.text.split()) == f"Did you mean /{command}?"
    assert ai_ctx.fake.requests == [] and ai_ctx.ui.asked == []


def test_a_command_name_in_a_longer_line_is_a_question(ai_ctx):
    dispatch(ai_ctx, "next steps?")
    assert sent_text(ai_ctx) == "next steps?"


def test_slash_ask_with_a_missing_file_says_so(ai_ctx, tmp_path):
    dispatch(ai_ctx, f"/ask what is this? --image {tmp_path / 'gone.png'}")

    assert "gone.png" in ai_ctx.ui.text and ai_ctx.fake.requests == []


def test_slash_ask_without_setup_names_practice_setup(ctx):
    dispatch(ctx, "/ask what is a heap?")
    assert "AI isn't set up yet." in ctx.ui.text and "Run `practice setup`." in ctx.ui.text


def test_slash_ask_holds_the_check_lock_while_it_answers(ctx, monkeypatch):
    held = []
    monkeypatch.setattr(
        services, "ask", lambda ctx, question, **kw: held.append(ctx.check_lock.locked())
    )

    dispatch(ctx, "/ask what is a heap?")
    dispatch(ctx, "what is a heap?")

    assert held == [True, True] and not ctx.check_lock.locked()


# --- /model ----------------------------------------------------------------------------------


def test_model_command_switches_provider(ai_ctx, memory_keyring):
    memory_keyring.passwords[(KEYRING_SERVICE, "openai")] = "test-openai-value-123"

    dispatch(ai_ctx, "/model openai")

    expected = AppConfig("openai", DEFAULT_MODELS["openai"])
    assert ai_ctx.config == expected and load_config() == expected
    assert status_text(ai_ctx).startswith(f"{DEFAULT_MODELS['openai']} · ")
    assert f"✓ Now using OpenAI · {DEFAULT_MODELS['openai']}" in ai_ctx.ui.text
    assert "test-openai-value-123" not in ai_ctx.ui.text


def test_model_command_with_a_model(ai_ctx, memory_keyring):
    memory_keyring.passwords[(KEYRING_SERVICE, "anthropic")] = "test-anthropic-value"

    dispatch(ai_ctx, "/model anthropic claude-opus-5-6")  # not the default

    assert ai_ctx.config == AppConfig("anthropic", "claude-opus-5-6") == load_config()


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("anthropic", "claude-fable-5-2"),
        ("openai", "gpt-6.3-astra"),
        ("openrouter", "anthropic/claude-mythos-5"),
    ],
)
def test_model_command_refuses_a_model_above_the_cap(ai_ctx, memory_keyring, provider, model):
    """Models up to each provider's Opus level are allowed; the app refuses the ones above."""
    memory_keyring.passwords[(KEYRING_SERVICE, provider)] = "test-provider-value"

    dispatch(ai_ctx, f"/model {provider} {model}")

    shown = " ".join(ai_ctx.ui.text.split())
    assert (
        f"The app supports models up to each provider's Opus level, and {model} is above it."
    ) in shown
    assert "Name another model." in shown
    assert ai_ctx.config == AppConfig("fake", "fake-1") and load_config() is None  # not saved


def test_model_command_shows_the_model_and_where_keys_are(ai_ctx, memory_keyring, monkeypatch):
    ai_ctx.config = AppConfig("anthropic", "claude-opus-5-5")
    memory_keyring.passwords[(KEYRING_SERVICE, "anthropic")] = "test-anthropic-value"
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-openrouter-value")

    dispatch(ai_ctx, "/model")

    lines = [" ".join(line.split()) for line in ai_ctx.ui.text.splitlines()]
    assert lines[0] == "Using Claude (Anthropic) · claude-opus-5-5"
    assert "anthropic Claude (Anthropic) key in the keychain" in lines
    assert "openai OpenAI no key" in lines
    assert "openrouter OpenRouter key in OPENROUTER_API_KEY" in lines
    assert "gemini Gemini (untested) no key" in lines
    assert "Switch with /model PROVIDER [MODEL]." in lines
    assert "test-anthropic-value" not in ai_ctx.ui.text
    assert "test-openrouter-value" not in ai_ctx.ui.text


def test_model_command_needs_the_providers_key(ai_ctx):
    dispatch(ai_ctx, "/model gemini")

    assert "No Gemini key found." in ai_ctx.ui.text
    assert "Run `practice setup`, or set GEMINI_API_KEY." in ai_ctx.ui.text
    assert ai_ctx.config == AppConfig("fake", "fake-1") and load_config() is None


def test_model_command_rejects_an_unknown_provider(ai_ctx):
    dispatch(ai_ctx, "/model cohere")
    assert "Unknown provider 'cohere'." in ai_ctx.ui.text
    assert "Choose one of: anthropic, openai, openrouter, gemini, litellm." in ai_ctx.ui.text


def test_model_command_keeps_the_proxys_address(ai_ctx, memory_keyring):
    memory_keyring.passwords[(KEYRING_SERVICE, "litellm")] = "test-proxy-value"
    ai_ctx.config = AppConfig("litellm", "old-model", "http://localhost:4000")

    dispatch(ai_ctx, "/model litellm new-model")

    assert ai_ctx.config == AppConfig("litellm", "new-model", "http://localhost:4000")
    assert load_config() == ai_ctx.config


def test_model_command_needs_the_proxys_address_and_a_model(ai_ctx, memory_keyring):
    memory_keyring.passwords[(KEYRING_SERVICE, "litellm")] = "test-proxy-value"

    dispatch(ai_ctx, "/model litellm some-model")
    assert "No base URL is set for the litellm provider." in ai_ctx.ui.text
    assert "Run `practice setup`" in ai_ctx.ui.text

    ai_ctx.config = AppConfig("litellm", "old-model", "http://localhost:4000")
    dispatch(ai_ctx, "/model litellm")
    assert "Name a model too: the LiteLLM proxy has no default." in ai_ctx.ui.text
    assert ai_ctx.config.model == "old-model"


def test_model_command_without_setup(ctx):
    dispatch(ctx, "/model")
    assert "AI isn't set up yet." in ctx.ui.text and "Run `practice setup`." in ctx.ui.text


def test_model_command_notes_an_environment_override(ai_ctx, memory_keyring, monkeypatch):
    memory_keyring.passwords[(KEYRING_SERVICE, "openai")] = "test-openai-value-123"
    monkeypatch.setenv("AEP_MODEL", "pinned-model")

    set_model(ai_ctx, "openai")

    assert "AEP_MODEL is set in your environment" in ai_ctx.ui.text


def test_model_command_keeps_the_environments_settings_in_use(ai_ctx, memory_keyring, monkeypatch):
    memory_keyring.passwords[(KEYRING_SERVICE, "openai")] = "test-openai-value-123"
    monkeypatch.setenv("AEP_MODEL", "pinned-model")

    set_model(ai_ctx, "openai")

    assert ai_ctx.config == AppConfig("openai", "pinned-model") == load_config()
    assert load_config(env={}) == AppConfig("openai", DEFAULT_MODELS["openai"])  # as saved


def test_model_command_names_aep_base_url_only_for_the_proxy(ai_ctx, memory_keyring, monkeypatch):
    memory_keyring.passwords[(KEYRING_SERVICE, "openai")] = "test-openai-value-123"
    memory_keyring.passwords[(KEYRING_SERVICE, "litellm")] = "test-proxy-value"
    monkeypatch.setenv("AEP_BASE_URL", "http://localhost:4001")

    set_model(ai_ctx, "openai")
    assert "AEP_BASE_URL" not in ai_ctx.ui.text  # it changes nothing for OpenAI

    ai_ctx.config = AppConfig("litellm", "old-model", "http://localhost:4000")
    set_model(ai_ctx, "litellm", "new-model")
    assert "AEP_BASE_URL is set in your environment" in ai_ctx.ui.text
    assert ai_ctx.config == AppConfig("litellm", "new-model", "http://localhost:4001")


def test_model_command_takes_at_most_two_arguments(ai_ctx):
    dispatch(ai_ctx, "/model openai a b")
    assert "Too many arguments for /model." in ai_ctx.ui.text


# --- The CLI ---------------------------------------------------------------------------------


def test_cli_ask_without_setup_explains_fix(cli_env):
    r = CliRunner().invoke(app, ["ask", "what is a heap?"])
    assert r.exit_code == 1 and "practice setup" in r.output and "Traceback" not in r.output


def test_cli_ask_streams_the_answer(cli_env, monkeypatch, sample_png, sample_pdf):
    save_config(AppConfig("anthropic", "m"))
    fake = FakeProvider([HEAP])
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)

    r = CliRunner().invoke(
        app,
        ["ask", "what is this?", "--image", str(sample_png), "--pdf", str(sample_pdf), "--web"],
        input="y\n",
    )

    assert r.exit_code == 0, r.output
    assert HEAP in r.output
    req = fake.requests[0]
    assert req.messages[-1].text == "what is this?" and req.web_search
    assert [a.path for a in req.attachments] == [sample_png, sample_pdf]


def test_cli_ask_with_a_missing_file_exits_1(cli_env, monkeypatch, tmp_path):
    save_config(AppConfig("anthropic", "m"))
    fake = FakeProvider([HEAP])
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)
    missing = tmp_path / "gone.pdf"

    r = CliRunner().invoke(app, ["ask", "what is this?", "--pdf", str(missing)])

    assert r.exit_code == 1 and "gone.pdf" in r.output and "Traceback" not in r.output
    assert fake.requests == []


def test_cli_ctrl_c_during_an_answer_exits_0_quietly(cli_env, monkeypatch):
    save_config(AppConfig("anthropic", "m"))
    fake = Interrupted([])
    monkeypatch.setattr(factory, "get_provider", lambda cfg: fake)

    r = CliRunner().invoke(app, ["ask", "what is a heap?"], input="y\n")

    assert r.exit_code == 0, r.output
    assert "(cancelled)" in r.output and "Cancelled." not in r.output
    assert fake.closed
