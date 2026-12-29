from dataclasses import replace
from datetime import date, datetime, timedelta

import pytest
from fakes import FakeUI
from typer.testing import CliRunner

from aep import services
from aep.checker import CheckResult
from aep.cli import app
from aep.content import RecallQuestion
from aep.errors import AEPError
from aep.progress import CheckRecord
from aep.render import check_report
from aep.services import (
    CheckOutcome,
    open_exercise,
    recall_round,
    run_session,
    session_minutes_left,
)

ALL_RIGHT = ["[1,2]", "O(1)"]  # the output and short questions, after choice 0
START = datetime(2026, 12, 21, 9, 0).astimezone()


def run(*args, **kwargs):
    return CliRunner().invoke(app, list(args), **kwargs)


def test_recall_round_grades_and_records(ctx):
    ctx.ui = FakeUI(choices=[0], texts=["[1,2]", "wrong"])

    answers = recall_round(ctx, count=3)

    assert [a.correct for a in answers] == [True, True, False]
    assert [a.question_id for a in answers] == ["py-r001", "py-r002", "py-r003"]
    assert [a.response for a in answers] == ["[1, 2]", "[1,2]", "wrong"]  # the choice's text
    assert set(ctx.progress.recall_cards()) == {q.id for q in ctx.content.recall.values()}


def test_recall_round_shows_code_feedback_explanation_and_resources(ctx):
    ctx.ui = FakeUI(choices=[1], texts=ALL_RIGHT)

    recall_round(ctx, count=3)

    text = ctx.ui.text
    assert "def collect(item, bucket=[]):" in text
    assert "✗ Not quite — answer: [1, 2]" in text
    assert "✓ Correct" in text
    assert "The default list is created once" in text
    assert "The Python Tutorial" in text


def test_missed_question_comes_back_same_day(ctx):
    ctx.ui = FakeUI(choices=[0], texts=["[1,2]", "wrong"])
    recall_round(ctx, count=3)

    ctx.ui = FakeUI(texts=["constant"])
    answers = recall_round(ctx, count=3)

    assert [(a.question_id, a.correct) for a in answers] == [("py-r003", True)]


def test_nothing_due_message(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)
    recall_round(ctx)
    ctx.ui = FakeUI()

    assert recall_round(ctx) == []

    assert "Nothing due — come back tomorrow." in ctx.ui.text


def test_recall_round_takes_today(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)
    recall_round(ctx)
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)

    assert len(recall_round(ctx, today=date.today() + timedelta(days=2))) == 3


def test_recall_round_filters_by_track(ctx):
    assert recall_round(ctx, track="algorithms") == []  # the fixture has only python


def test_recall_round_rejects_an_unknown_track(ctx):
    with pytest.raises(AEPError, match="Unknown track"):
        recall_round(ctx, track="practical")


def use_questions(ctx, *ids_and_tracks):
    """Replace the recall bank with short questions, all answered "yes", in this order."""
    questions = {
        qid: RecallQuestion(
            id=qid,
            track=track,
            level="easy",
            type="short",
            question=f"Question {qid}?",
            answer="yes",
            explanation="Because.",
            resources=["python-docs-tutorial"],
        )
        for qid, track in ids_and_tracks
    }
    ctx.content = replace(ctx.content, recall=questions)
    ctx.ui = FakeUI(texts=["yes"] * len(questions))


TWO_TRACKS = (
    ("al-r001", "algorithms"),
    ("al-r002", "algorithms"),
    ("al-r003", "algorithms"),
    ("al-r004", "algorithms"),
    ("py-r001", "python"),
    ("py-r002", "python"),
)


def asked(ctx, **kwargs):
    return [answer.question_id for answer in recall_round(ctx, **kwargs)]


def test_new_questions_alternate_between_tracks(ctx):
    use_questions(ctx, *TWO_TRACKS)

    # The longer track's extra questions follow, each asked once.
    assert asked(ctx) == ["al-r001", "py-r001", "al-r002", "py-r002", "al-r003", "al-r004"]


def test_one_track_keeps_file_order(ctx):
    use_questions(ctx, *TWO_TRACKS)

    assert asked(ctx, track="algorithms") == ["al-r001", "al-r002", "al-r003", "al-r004"]


def test_due_questions_still_come_before_new_ones(ctx):
    use_questions(ctx, *TWO_TRACKS)
    ctx.progress.record_recall("al-r003", False)  # due today

    assert asked(ctx, count=3) == ["al-r003", "al-r001", "py-r001"]


def test_new_questions_still_alternate_after_a_one_track_round(ctx):
    use_questions(ctx, *TWO_TRACKS)
    recall_round(ctx, track="algorithms", count=2)
    ctx.ui = FakeUI(texts=["yes"] * len(TWO_TRACKS))

    assert asked(ctx) == ["al-r003", "py-r001", "al-r004", "py-r002"]


def test_session_warm_up_mixes_tracks(ctx):
    use_questions(ctx, *TWO_TRACKS)

    run_session(ctx)

    assert set(ctx.progress.recall_cards()) == {
        "al-r001",
        "py-r001",
        "al-r002",
        "py-r002",
        "al-r003",
    }


def test_unasked_course_questions_are_never_unseen_picks(course_ctx):
    course = {q.id for q in course_ctx.content.recall.values() if q.course}
    assert course == {"ai-r904", "ai-r905", "ai-r906"}
    course_ctx.ui = FakeUI(texts=["wrong"] * 6)

    assert asked(course_ctx) == ["ai-r901", "ai-r902", "ai-r903"]
    # The three just missed are due again; the course ones still have no card.
    course_ctx.ui = FakeUI(texts=["wrong"] * 6)
    run_session(course_ctx)

    assert set(course_ctx.progress.recall_cards()) == {"ai-r901", "ai-r902", "ai-r903"}


def test_session_warm_up_caps_course_questions(ctx):
    course = [f"ai-r{n}" for n in range(901, 911)]  # sorted ahead of the drill cards
    drill = ["py-r001", "py-r002", "py-r003"]
    use_questions(ctx, *((qid, "python") for qid in drill))
    ctx.content = replace(
        ctx.content,
        recall=ctx.content.recall
        | {
            qid: ctx.content.recall["py-r001"].model_copy(
                update={"id": qid, "track": "ai-engineering", "topic": "t01", "course": True}
            )
            for qid in course
        },
    )
    for qid in course + drill:
        ctx.progress.record_recall(qid, False)  # due today
    ctx.ui = FakeUI(texts=["yes"] * 5)

    run_session(ctx)

    seen = {qid: card.seen for qid, card in ctx.progress.recall_cards().items()}
    assert {qid for qid, times in seen.items() if times == 2} == {"ai-r901", "ai-r902", *drill}

    # /recall has no cap: the course questions still due are all asked.
    ctx.ui = FakeUI(texts=["yes"] * 8)
    assert asked(ctx) == course[2:]


def test_warm_up_caps_course_questions_across_courses(ctx):
    tracks = {"ai": ("ai-engineering", "t01"), "sd": ("system-design", "s01")}
    drill = ["py-r001", "py-r002", "py-r003"]
    use_questions(ctx, *((qid, "python") for qid in drill))
    course = {
        f"{prefix}-r{n}": ctx.content.recall["py-r001"].model_copy(
            update={"id": f"{prefix}-r{n}", "track": track, "topic": topic, "course": True}
        )
        for prefix, (track, topic) in tracks.items()
        for n in range(901, 911)
    }
    ctx.content = replace(ctx.content, recall=ctx.content.recall | course)
    for qid in [*course, *drill]:
        ctx.progress.record_recall(qid, False)  # due today
    ctx.ui = FakeUI(texts=["yes"] * 5)

    run_session(ctx)

    seen = {qid for qid, card in ctx.progress.recall_cards().items() if card.seen == 2}
    assert len(seen) == 5 and set(drill) < seen
    assert len(seen & set(course)) == 2  # two in all, not two for each course


@pytest.mark.parametrize(("shell", "where"), [(True, "/course"), (False, "`practice course`")])
def test_a_track_of_course_questions_says_where_they_start(ctx, shell, where):
    use_questions(ctx, ("py-r001", "python"))
    course = {
        qid: ctx.content.recall["py-r001"].model_copy(
            update={"id": qid, "track": "system-design", "topic": "s01", "course": True}
        )
        for qid in ("sd-r901", "sd-r902")
    }
    ctx.content = replace(ctx.content, recall=ctx.content.recall | course)
    ctx.shell = shell

    assert recall_round(ctx, track="system-design") == []

    assert ctx.ui.text.strip() == (
        f"The system-design questions join recall once a quiz or test in {where} has asked them."
    )

    # Once one has a card, the usual message.
    ctx.progress.record_recall("sd-r901", True)
    ctx.ui = FakeUI()
    assert recall_round(ctx, track="system-design") == []
    assert ctx.ui.text.strip() == "Nothing due — come back tomorrow."


def test_existing_ai_questions_still_unseen_picks(ctx):
    use_questions(ctx, ("ai-r001", "ai-engineering"), ("ai-r002", "ai-engineering"))

    assert asked(ctx, course_cap=0) == ["ai-r001", "ai-r002"]


def test_session_runs_recall_then_opens_exercise(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)

    exercise = run_session(ctx, minutes=20)

    assert exercise is not None and exercise.id == "py-99-demo"
    assert ctx.ui.texts == [] and ctx.ui.choices == []
    assert "[py-99-demo] Add two numbers" in ctx.ui.output[-1]
    assert ctx.session_started is not None and ctx.session_minutes == 20
    assert ctx.progress.current_exercise() == "py-99-demo"


def test_session_minutes_left(ctx):
    assert session_minutes_left(ctx) is None  # no session
    ctx.session_started, ctx.session_minutes = START, 30

    assert session_minutes_left(ctx, now=START + timedelta(minutes=10, seconds=30)) == 19
    next_estimate = open_exercise(ctx).meta.est_minutes
    just_enough = START + timedelta(minutes=30 - next_estimate)
    assert session_minutes_left(ctx, now=just_enough) == next_estimate
    assert session_minutes_left(ctx, now=just_enough + timedelta(seconds=1)) is None


def test_session_minutes_left_is_none_when_nothing_is_left(ctx, monkeypatch):
    ctx.session_started, ctx.session_minutes = START, 30
    monkeypatch.setattr(services, "pick_next", lambda *args, **kwargs: None)

    assert session_minutes_left(ctx, now=START) is None


@pytest.mark.parametrize(
    ("newly_solved", "minutes_left", "shown"),
    [(True, 12, True), (False, 12, False), (True, None, False)],
)
def test_check_report_time_left_line(fixture_exercise, newly_solved, minutes_left, shown):
    record = CheckRecord(False, newly_solved, True if newly_solved else None)
    outcome = CheckOutcome(fixture_exercise, CheckResult("passed", (), "", 0.1), record)
    ui = FakeUI()

    ui.show(check_report(outcome, minutes_left=minutes_left))

    assert ("≈12 min left — /next for another" in ui.text) is shown


def test_cli_recall_runs_a_round(cli_env):
    r = run("recall", "--track", "python", "--count", "1", input="1\n")

    assert r.exit_code == 0, r.output
    assert "✓ Correct" in r.output


def test_multiple_choice_shows_the_question_once_then_the_choices(cli_env):
    r = run("recall", "--count", "1", input="1\n")

    assert r.output.count("What does this print?") == 1
    question = r.output.index("What does this print?")
    code = r.output.index("def collect(item, bucket=[]):")
    assert question < code < r.output.index("Pick one") < r.output.index("1. [1, 2]")
    assert r.output.startswith("\nWhat does this print?")  # set off by a blank line


def test_cli_recall_rejects_a_count_below_one(cli_env):
    assert run("recall", "--count", "0").exit_code == 2


def test_cli_session(cli_env):
    r = run("session", "--minutes", "15", input="1\n[1, 2]\nO(1)\n")

    assert r.exit_code == 0, r.output
    assert "[py-99-demo]" in r.output


# --- "Ask AI for more" -----------------------------------------------------------------------

MORE = ("confirm", "Ask the AI about this?", None)


def test_with_ai_set_up_each_answer_offers_ask_ai_for_more(make_ai_ctx):
    # A yes for the first question, then consent; a no for the second.
    ai_ctx = make_ai_ctx(
        ["Defaults are evaluated once."], choices=[0], texts=["[1,2]"], confirms=[True, True, False]
    )

    answers = recall_round(ai_ctx, count=2)

    assert [a.question_id for a in answers] == ["py-r001", "py-r002"]
    assert [entry for entry in ai_ctx.ui.asked if entry == MORE] == [MORE, MORE]
    assert ai_ctx.progress.help_events(None) == [("recall_ai", "py-r001")]
    assert "THEIR ANSWER\n[1, 2]" in ai_ctx.fake.requests[0].messages[-1].text
    text = ai_ctx.ui.text
    assert text.index("✓ Correct") < text.index("Defaults are evaluated once.")


def test_without_ai_no_follow_up_is_offered(ctx):
    ctx.ui = FakeUI(choices=[0], texts=ALL_RIGHT)
    recall_round(ctx, count=3)
    assert [kind for kind, _, _ in ctx.ui.asked] == ["choose", "ask_text", "ask_text"]


def test_the_offer_takes_enter_as_no(make_ai_ctx, monkeypatch):
    ai_ctx = make_ai_ctx([], choices=[0], confirms=[False])
    defaults = []
    confirm = ai_ctx.ui.confirm
    monkeypatch.setattr(
        ai_ctx.ui,
        "confirm",
        lambda question, *, default=False: defaults.append(default) or confirm(question),
    )

    recall_round(ai_ctx, count=1)

    assert defaults == [False] and ai_ctx.fake.requests == []
    assert ("choose", "", ["Continue", "Ask AI for more"]) not in ai_ctx.ui.asked


def test_an_error_from_ask_ai_for_more_is_shown_and_the_round_goes_on(make_ai_ctx):
    ai_ctx = make_ai_ctx([""], choices=[0], texts=["[1,2]"], confirms=[True, True, False])

    answers = recall_round(ai_ctx, count=2)

    assert len(answers) == 2
    assert "The model sent an empty reply." in ai_ctx.ui.text
    assert ai_ctx.progress.help_events(None) == []


def test_ask_ai_for_more_holds_the_check_lock(make_ai_ctx, monkeypatch):
    ai_ctx = make_ai_ctx([], choices=[0], confirms=[True])
    held = []
    monkeypatch.setattr(
        services, "recall_more", lambda ctx, qid, answer: held.append(ctx.check_lock.locked())
    )

    recall_round(ai_ctx, count=1)

    assert held == [True] and not ai_ctx.check_lock.locked()
