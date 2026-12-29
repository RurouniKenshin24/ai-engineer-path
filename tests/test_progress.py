import sqlite3
import threading
from datetime import date, datetime, timedelta

import pytest

from aep.checker import CheckResult
from aep.paths import data_dir
from aep.progress import (
    _MIGRATIONS,
    CheckRecord,
    CourseTestRecord,
    Progress,
    TrackLevelCount,
)
from aep.srs import Card

START = datetime(2027, 1, 4, 9, 0).astimezone()


class Clock:
    def __init__(self):
        self.now = START

    def __call__(self):
        return self.now

    def advance(self, **delta):
        self.now += timedelta(**delta)


def passed():
    return CheckResult("passed", (), "", 0.1)


def failed():
    return CheckResult("failed", (), "", 0.1)


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def progress(clock):
    with Progress(data_dir() / "progress.db", clock=clock) as store:
        yield store


def test_check_on_unmodified_starter_does_not_unlock(progress):
    rec = progress.record_check("py-01", failed(), modified=False)
    assert not rec.newly_unlocked and not progress.hints_unlocked("py-01")


def test_failed_check_after_edit_unlocks_once(progress):
    assert progress.record_check("py-01", failed(), modified=True).newly_unlocked
    assert not progress.record_check("py-01", failed(), modified=True).newly_unlocked
    assert progress.hints_unlocked("py-01")


@pytest.mark.parametrize("status", ["error", "timeout"])
def test_error_and_timeout_after_edit_unlock(progress, status):
    result = CheckResult(status, (), "", 0.1)
    assert progress.record_check("py-01", result, modified=True).newly_unlocked


def test_solve_without_help_counts_without_ai(progress):
    progress.start_exercise("py-01", "python", "easy")
    rec = progress.record_check("py-01", passed(), modified=True)
    assert rec.newly_solved and rec.solved_without_ai
    assert not rec.newly_unlocked
    assert progress.is_solved("py-01")
    assert progress.stats().without_ai == 1


def test_help_before_solve_counts_with_help(progress):
    progress.record_help("py-01", "hint1")  # same instant as the check: still counts
    rec = progress.record_check("py-01", passed(), modified=True)
    assert rec == CheckRecord(newly_unlocked=False, newly_solved=True, solved_without_ai=False)
    assert progress.solved() == {"py-01": False}
    stats = progress.stats()
    assert (stats.without_ai, stats.with_help) == (0, 1)


def test_help_counts_even_if_the_clock_went_backwards(progress, clock):
    progress.record_help("py-01", "ask")
    clock.advance(hours=-1)
    assert progress.record_check("py-01", passed(), modified=True).solved_without_ai is False


def test_unrelated_help_does_not_count_against_an_exercise(progress):
    progress.record_help(None, "recall_ai", "q-1")
    progress.record_help("py-02", "ask")
    assert progress.record_check("py-01", passed(), modified=True).solved_without_ai


def test_help_after_solve_does_not_change_result(progress, clock):
    progress.record_check("py-01", passed(), modified=True)
    clock.advance(minutes=1)
    progress.record_help("py-01", "ask")
    progress.record_check("py-01", passed(), modified=True)
    assert progress.solved() == {"py-01": True}


def test_second_pass_is_not_newly_solved(progress):
    progress.record_check("py-01", passed(), modified=True)
    rec = progress.record_check("py-01", passed(), modified=True)
    assert rec == CheckRecord(newly_unlocked=False, newly_solved=False, solved_without_ai=None)
    assert progress.stats().without_ai == 1


def test_help_events_are_listed_oldest_first(progress, clock):
    progress.record_help("py-01", "hint1")
    clock.advance(minutes=1)
    progress.record_help("py-01", "ask", "why a dict?")
    assert progress.help_events("py-01") == [("hint1", ""), ("ask", "why a dict?")]
    assert progress.help_events("py-02") == []


def test_record_help_returns_the_event_whose_detail_can_change(progress):
    first = progress.record_help("py-01", "hint3", "Step one.")
    second = progress.record_help("py-01", "ask", "why?")
    assert first != second

    progress.update_help_detail(first, "Step one. Step two.")

    assert progress.help_events("py-01") == [("hint3", "Step one. Step two."), ("ask", "why?")]


def test_help_events_without_an_exercise(progress):
    progress.record_help(None, "recall_ai", "py-r003")
    progress.record_help("py-01", "ask")
    assert progress.help_events(None) == [("recall_ai", "py-r003")]
    assert progress.help_events("py-01") == [("ask", "")]


def test_max_hint_level(progress):
    assert progress.max_hint_level("py-01") == 0
    progress.record_help("py-01", "ask")
    assert progress.max_hint_level("py-01") == 0
    progress.record_help("py-01", "hint1")
    progress.record_help("py-01", "hint2")
    assert progress.max_hint_level("py-01") == 2


def test_current_and_started_exercises(progress):
    assert progress.current_exercise() is None
    progress.start_exercise("py-01", "python", "easy")
    progress.start_exercise("py-01", "python", "easy")
    progress.record_check("py-02", failed(), modified=True)  # checked but never started
    assert progress.started_ids() == {"py-01"}
    progress.set_current_exercise("py-01")
    progress.set_current_exercise("py-02")
    assert progress.current_exercise() == "py-02"
    progress.set_current_exercise(None)
    assert progress.current_exercise() is None


def test_streak_counts_consecutive_days_and_survives_until_tomorrow(progress, clock):
    assert progress.stats().streak == 0
    progress.record_check("py-01", failed(), modified=False)
    clock.advance(days=1)
    progress.record_recall("q-1", True)
    clock.advance(days=1)
    progress.record_check("py-01", failed(), modified=True)
    assert progress.stats().streak == 3
    clock.advance(days=1)
    assert progress.stats().streak == 3
    clock.advance(days=1)
    assert progress.stats().streak == 0
    progress.record_recall("q-1", True)
    assert progress.stats().streak == 1


def test_by_track_level_counts(progress):
    for exercise_id, track, level in [
        ("py-01", "python", "easy"),
        ("py-02", "python", "easy"),
        ("al-01", "algorithms", "hard"),
        ("al-02", "algorithms", "medium"),  # started, never solved
    ]:
        progress.start_exercise(exercise_id, track, level)
    progress.record_help("py-02", "hint1")
    for exercise_id in ("py-01", "py-02", "al-01", "no-start"):
        progress.record_check(exercise_id, passed(), modified=True)

    stats = progress.stats()

    assert stats.by_track_level == {
        ("python", "easy"): TrackLevelCount(without_ai=1, with_help=1),
        ("algorithms", "hard"): TrackLevelCount(without_ai=1, with_help=0),
    }
    assert (stats.without_ai, stats.with_help) == (3, 1)  # totals include "no-start"


def test_recall_cards_persist_across_reopen(tmp_path):
    clock = Clock()
    db = tmp_path / "new" / "folder" / "progress.db"
    today = date(2027, 1, 4)
    with Progress(db, clock=clock) as store:
        assert store.record_recall("q-1", True) == Card(1, today + timedelta(days=1), 1, 1)
        clock.advance(days=1)
        second = store.record_recall("q-1", True)
        store.record_recall("q-2", False)
    with Progress(db, clock=clock) as store:
        assert store.recall_cards() == {
            "q-1": second,
            "q-2": Card(1, today + timedelta(days=1), 1, 0),
        }
        assert second == Card(2, today + timedelta(days=4), 2, 2)
        stats = store.stats()
        assert (stats.recall_answered, stats.recall_correct) == (3, 2)


def test_flags_round_trip(progress):
    assert progress.get_flag("seen_intro") is None
    progress.set_flag("seen_intro", "yes")
    progress.set_flag("seen_intro", "no")
    assert progress.get_flag("seen_intro") == "no"


def test_record_check_from_another_thread_lands(progress):
    thread = threading.Thread(
        target=progress.record_check, args=("py-01", passed()), kwargs={"modified": True}
    )
    thread.start()
    thread.join()
    assert progress.is_solved("py-01")


def test_schema_version_is_set_and_reopen_keeps_data(tmp_path):
    db = tmp_path / "progress.db"
    with Progress(db) as store:
        store.set_flag("k", "v")
    with Progress(db) as store:
        assert store.get_flag("k") == "v"
    connection = sqlite3.connect(db)
    assert connection.execute("PRAGMA user_version").fetchone() == (3,)
    connection.close()


def test_close_releases_the_connection(tmp_path):
    store = Progress(tmp_path / "progress.db")
    store.close()
    store.close()
    with pytest.raises(sqlite3.ProgrammingError):
        store.get_flag("k")


def test_page_read_is_idempotent(progress, clock):
    assert progress.pages_read() == {}

    progress.mark_page_read("t01-demo", "01-what-it-is.md")
    progress.mark_page_read("t01-demo", "01-what-it-is.md")
    progress.mark_page_read("t01-demo", "02-scoring.md")
    progress.mark_page_read("t02-other", "01-what-it-is.md")

    assert progress.pages_read() == {
        "t01-demo": {"01-what-it-is.md", "02-scoring.md"},
        "t02-other": {"01-what-it-is.md"},
    }
    assert progress.stats().streak == 1
    clock.advance(days=1)
    progress.mark_page_read("t01-demo", "01-what-it-is.md")  # reading again is activity too
    assert progress.stats().streak == 2


def test_course_test_round_trip(tmp_path):
    clock = Clock()
    db = tmp_path / "progress.db"
    with Progress(db, clock=clock) as store:
        assert store.course_tests() == []
        scores = {"t01-demo": (2, 3), "t02-other": (0, 1)}
        test_id = store.record_course_test("quick", scores, course="demo")
    with Progress(db, clock=clock) as store:
        assert store.course_tests() == [CourseTestRecord(test_id, START, "quick", scores, "demo")]


def test_course_tests_newest_first(progress, clock):
    ids = []
    for kind in ("quick", "full", "quick", "full", "quick", "full"):
        ids.append(progress.record_course_test(kind, {"t01-demo": (1, 2)}, course="demo"))
        clock.advance(minutes=1)

    assert [record.id for record in progress.course_tests()] == ids[:0:-1]  # five by default
    newest = progress.course_tests(limit=2)
    assert [(record.id, record.kind) for record in newest] == [(ids[5], "full"), (ids[4], "quick")]
    assert newest[0].taken_at == START + timedelta(minutes=5)


def test_course_tests_filter_by_course(progress):
    alpha = [
        progress.record_course_test("quick", {"t01-demo": (1, 2)}, course="alpha"),
        progress.record_course_test("full", {"t02-other": (0, 3)}, course="alpha"),
    ]
    beta = progress.record_course_test("quick", {"s01-demo": (1, 1)}, course="beta")

    assert [(r.id, r.course) for r in progress.course_tests()] == [
        (beta, "beta"),
        (alpha[1], "alpha"),
        (alpha[0], "alpha"),
    ]
    assert [r.id for r in progress.course_tests(course="alpha")] == alpha[::-1]
    assert [r.id for r in progress.course_tests(course="beta")] == [beta]
    assert progress.course_tests(course="gamma") == []
    # The limit counts the course's tests only, with or without a filter on topics.
    assert [r.id for r in progress.course_tests(limit=1, course="alpha")] == [alpha[1]]
    [record] = progress.course_tests(limit=1, course="alpha", topic_ids={"t01-demo", "s01-demo"})
    assert record.id == alpha[0]


_V2_TABLES = {  # each table with the columns it had at schema 2
    "exercises": "id, track, level, started_at, unlocked, solved_at, solved_without_ai",
    "help_events": "id, exercise_id, kind, detail, at",
    "recall_cards": "question_id, box, due, seen, correct",
    "activity": "day",
    "flags": "key, value",
    "current": "slot, exercise_id",
    "course_pages": "topic_id, page, read_at",
    "course_tests": "id, taken_at, kind",
    "course_test_scores": "test_id, topic_id, asked, correct",
}


def test_v2_database_migrates_to_v3_without_loss(tmp_path):
    db = tmp_path / "progress.db"
    today = START.date()
    at = START.isoformat()
    connection = sqlite3.connect(db)
    for step in _MIGRATIONS[:2]:
        for statement in step:
            connection.execute(statement)
    connection.execute("PRAGMA user_version = 2")
    rows = {
        "exercises": [("py-01", "python", "easy", at, 1, at, 0)],
        "help_events": [
            (1, "py-01", "hint1", "a hint", at),
            (2, None, "recall_ai", "ai-r001", at),
            (3, None, "design_review", "t10-rag", at),
        ],
        "recall_cards": [
            ("ai-r001", 2, (today + timedelta(days=3)).isoformat(), 4, 3),
            ("ai-r100", 1, today.isoformat(), 1, 0),
        ],
        "activity": [(today.isoformat(),)],
        "flags": [("seen_intro", "yes")],
        "current": [(1, "py-01")],
        "course_pages": [
            ("t01-llm-fundamentals", "01-tokens.md", at),
            ("t10-rag", "01-the-rag-pipeline.md", at),
        ],
        "course_tests": [(1, at, "full")],
        "course_test_scores": [(1, "t01-llm-fundamentals", 3, 2), (1, "t10-rag", 3, 1)],
    }
    for table, table_rows in rows.items():
        marks = ", ".join("?" * len(table_rows[0]))
        connection.executemany(f"INSERT INTO {table} VALUES ({marks})", table_rows)
    connection.commit()
    connection.close()

    def every_row():
        connection = sqlite3.connect(db)
        try:
            return {
                table: connection.execute(
                    f"SELECT {columns} FROM {table} ORDER BY rowid"
                ).fetchall()
                for table, columns in _V2_TABLES.items()
            }
        finally:
            connection.close()

    before = every_row()

    with Progress(db) as store:
        scores = {"t01-llm-fundamentals": (2, 3), "t10-rag": (1, 3)}
        assert store.course_tests() == [
            CourseTestRecord(1, START, "full", scores, "ai-engineering")
        ]
        assert store.course_tests(course="ai-engineering") == store.course_tests()
        assert set(store.pages_read()) == {"t01-llm-fundamentals", "t10-rag"}
        assert ("design_review", "t10-rag") in store.help_events(None)

    assert every_row() == before
    connection = sqlite3.connect(db)
    assert connection.execute("PRAGMA user_version").fetchone() == (3,)
    connection.close()


_V1_TABLES = ("exercises", "help_events", "recall_cards", "activity", "flags", "current")


def _rows(db):
    connection = sqlite3.connect(db)
    try:
        return {
            table: connection.execute(f"SELECT * FROM {table} ORDER BY 1").fetchall()
            for table in _V1_TABLES
        }
    finally:
        connection.close()


def test_v1_database_migrates_without_loss(tmp_path):
    db = tmp_path / "progress.db"
    today = START.date()
    connection = sqlite3.connect(db)
    for statement in _MIGRATIONS[0]:
        connection.execute(statement)
    connection.execute("PRAGMA user_version = 1")
    connection.executemany(
        "INSERT INTO exercises VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("py-01", "python", "easy", START.isoformat(), 1, START.isoformat(), 0),
            ("al-01", "algorithms", "hard", START.isoformat(), 0, None, None),
        ],
    )
    connection.execute(
        "INSERT INTO help_events VALUES (1, 'py-01', 'hint1', 'a hint', ?)", (START.isoformat(),)
    )
    connection.executemany(
        "INSERT INTO recall_cards VALUES (?, ?, ?, ?, ?)",
        [
            (f"ai-r{n:03}", n % 5 + 1, (today + timedelta(days=n % 7)).isoformat(), n, n // 2)
            for n in range(1, 41)
        ],
    )
    connection.execute("INSERT INTO activity VALUES (?)", (today.isoformat(),))
    connection.execute("INSERT INTO flags VALUES ('seen_intro', 'yes')")
    connection.execute("INSERT INTO current VALUES (1, 'al-01')")
    connection.commit()
    connection.close()
    before = _rows(db)

    with Progress(db) as store:
        assert store.pages_read() == {} and store.course_tests() == []
        assert store.recall_cards()["ai-r040"] == Card(1, today + timedelta(days=5), 40, 20)

    assert _rows(db) == before
    connection = sqlite3.connect(db)
    assert connection.execute("PRAGMA user_version").fetchone() == (3,)
    connection.close()
