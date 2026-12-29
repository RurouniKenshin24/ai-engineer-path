"""The app's one local store (SQLite): exercises, help events, recall cards, activity and
course progress.

"Solved without AI" is only honest if every help event lands here: an exercise counts as
without-AI only if no help event for it was recorded before the check that solved it.
"""

import sqlite3
import threading
from collections.abc import Callable, Container, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal, Self

from aep.checker import CheckResult
from aep.srs import Card, review

HelpKind = Literal["hint1", "hint2", "hint3", "ask", "recall_ai", "design_review"]
CourseTestKind = Literal["quick", "full"]

_HINT_LEVELS: dict[str, int] = {"hint1": 1, "hint2": 2, "hint3": 3}

# One step per schema version: step N takes the database from user_version N to N + 1.
# Append new steps; never edit one that has shipped.
_MIGRATIONS: tuple[tuple[str, ...], ...] = (
    (
        # track, level and started_at stay NULL for an exercise checked but never started.
        """CREATE TABLE exercises (
            id TEXT PRIMARY KEY,
            track TEXT,
            level TEXT,
            started_at TEXT,
            unlocked INTEGER NOT NULL DEFAULT 0,
            solved_at TEXT,
            solved_without_ai INTEGER
        )""",
        """CREATE TABLE help_events (
            id INTEGER PRIMARY KEY,
            exercise_id TEXT,
            kind TEXT NOT NULL,
            detail TEXT NOT NULL,
            at TEXT NOT NULL
        )""",
        "CREATE INDEX help_events_by_exercise ON help_events (exercise_id)",
        """CREATE TABLE recall_cards (
            question_id TEXT PRIMARY KEY,
            box INTEGER NOT NULL,
            due TEXT NOT NULL,
            seen INTEGER NOT NULL,
            correct INTEGER NOT NULL
        )""",
        "CREATE TABLE activity (day TEXT PRIMARY KEY)",
        "CREATE TABLE flags (key TEXT PRIMARY KEY, value TEXT NOT NULL)",
        # At most one row: the exercise the learner is on.
        "CREATE TABLE current (slot INTEGER PRIMARY KEY CHECK (slot = 1), exercise_id TEXT)",
    ),
    (
        """CREATE TABLE course_pages (
            topic_id TEXT NOT NULL,
            page TEXT NOT NULL,
            read_at TEXT NOT NULL,
            PRIMARY KEY (topic_id, page)
        )""",
        """CREATE TABLE course_tests (
            id INTEGER PRIMARY KEY,
            taken_at TEXT NOT NULL,
            kind TEXT NOT NULL
        )""",
        """CREATE TABLE course_test_scores (
            test_id INTEGER NOT NULL,
            topic_id TEXT NOT NULL,
            asked INTEGER NOT NULL,
            correct INTEGER NOT NULL
        )""",
    ),
    # Every test stored before this step was of the one course there was.
    ("ALTER TABLE course_tests ADD COLUMN course TEXT NOT NULL DEFAULT 'ai-engineering'",),
)


@dataclass(frozen=True)
class CheckRecord:
    newly_unlocked: bool
    newly_solved: bool
    solved_without_ai: bool | None  # None unless newly_solved


@dataclass(frozen=True)
class TrackLevelCount:
    without_ai: int
    with_help: int


@dataclass(frozen=True)
class Stats:
    without_ai: int  # solved exercises
    with_help: int  # solved exercises
    streak: int
    # Keyed by (track, level). A solved exercise that was never started has neither,
    # so it is in the totals above but not here.
    by_track_level: dict[tuple[str, str], TrackLevelCount]
    recall_answered: int
    recall_correct: int


@dataclass(frozen=True)
class CourseTestRecord:
    id: int
    taken_at: datetime
    kind: CourseTestKind
    scores: dict[str, tuple[int, int]]  # topic id → (correct, asked)
    course: str  # course id


def _local_now() -> datetime:
    return datetime.now().astimezone()


class Progress:
    """Safe to share between threads: the save watcher records checks in the background."""

    def __init__(self, db_path: Path, *, clock: Callable[[], datetime] = _local_now):
        self._clock = clock
        self._lock = threading.RLock()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        # isolation_level=None: no implicit transactions, _write() opens them itself.
        self._db = sqlite3.connect(db_path, isolation_level=None, check_same_thread=False)
        try:
            self._migrate()
        except BaseException:
            self._db.close()
            raise

    def close(self) -> None:
        with self._lock:
            self._db.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def start_exercise(self, exercise_id: str, track: str, level: str) -> None:
        with self._write() as db:
            db.execute(
                """INSERT INTO exercises (id, track, level, started_at) VALUES (?, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET
                    track = excluded.track,
                    level = excluded.level,
                    started_at = excluded.started_at
                WHERE started_at IS NULL""",
                (exercise_id, track, level, self._clock().isoformat()),
            )

    def current_exercise(self) -> str | None:
        rows = self._read("SELECT exercise_id FROM current")
        return rows[0][0] if rows else None

    def set_current_exercise(self, exercise_id: str | None) -> None:
        with self._write() as db:
            db.execute(
                "INSERT OR REPLACE INTO current (slot, exercise_id) VALUES (1, ?)", (exercise_id,)
            )

    def record_check(self, exercise_id: str, result: CheckResult, *, modified: bool) -> CheckRecord:
        with self._write() as db:
            now = self._clock()
            self._mark_active(db, now.date())
            db.execute("INSERT OR IGNORE INTO exercises (id) VALUES (?)", (exercise_id,))
            unlocked, solved_at = db.execute(
                "SELECT unlocked, solved_at FROM exercises WHERE id = ?", (exercise_id,)
            ).fetchone()

            newly_unlocked = modified and not result.all_passed and not unlocked
            if newly_unlocked:
                db.execute("UPDATE exercises SET unlocked = 1 WHERE id = ?", (exercise_id,))

            newly_solved = result.all_passed and solved_at is None
            without_ai = None
            if newly_solved:
                # Every stored event happened before this check. Comparing timestamps
                # instead would miss some if the system clock was set back.
                helped = db.execute(
                    "SELECT 1 FROM help_events WHERE exercise_id = ? LIMIT 1", (exercise_id,)
                ).fetchone()
                without_ai = helped is None
                db.execute(
                    "UPDATE exercises SET solved_at = ?, solved_without_ai = ? WHERE id = ?",
                    (now.isoformat(), without_ai, exercise_id),
                )
        return CheckRecord(newly_unlocked, newly_solved, without_ai)

    def hints_unlocked(self, exercise_id: str) -> bool:
        return bool(
            self._read("SELECT 1 FROM exercises WHERE id = ? AND unlocked = 1", (exercise_id,))
        )

    def record_help(self, exercise_id: str | None, kind: HelpKind, detail: str = "") -> int:
        """Record a help event; returns its id, for update_help_detail."""
        with self._write() as db:
            cursor = db.execute(
                "INSERT INTO help_events (exercise_id, kind, detail, at) VALUES (?, ?, ?, ?)",
                (exercise_id, kind, detail, self._clock().isoformat()),
            )
        assert cursor.lastrowid is not None  # set by every INSERT
        return cursor.lastrowid

    def update_help_detail(self, event_id: int, detail: str) -> None:
        """Replace an event's detail, as when a streamed answer recorded at its first chunk ends."""
        with self._write() as db:
            db.execute("UPDATE help_events SET detail = ? WHERE id = ?", (detail, event_id))

    def help_events(self, exercise_id: str | None) -> list[tuple[HelpKind, str]]:
        """Oldest first. None: the events for no exercise: recall_ai and design_review."""
        return self._read(
            "SELECT kind, detail FROM help_events WHERE exercise_id IS ? ORDER BY id",
            (exercise_id,),
        )

    def max_hint_level(self, exercise_id: str) -> int:
        """The highest hint level used, 0 to 3."""
        return max(
            (_HINT_LEVELS.get(kind, 0) for kind, _ in self.help_events(exercise_id)), default=0
        )

    def is_solved(self, exercise_id: str) -> bool:
        return exercise_id in self.solved()

    def solved(self) -> dict[str, bool]:
        """Solved exercise ids, each with whether it was solved without AI."""
        rows = self._read("SELECT id, solved_without_ai FROM exercises WHERE solved_at IS NOT NULL")
        return {exercise_id: bool(without_ai) for exercise_id, without_ai in rows}

    def started_ids(self) -> set[str]:
        rows = self._read("SELECT id FROM exercises WHERE started_at IS NOT NULL")
        return {exercise_id for (exercise_id,) in rows}

    def record_recall(self, question_id: str, correct: bool) -> Card:
        with self._write() as db:
            today = self._clock().date()
            self._mark_active(db, today)
            card = review(self.recall_cards().get(question_id), correct, today)
            db.execute(
                """INSERT OR REPLACE INTO recall_cards (question_id, box, due, seen, correct)
                VALUES (?, ?, ?, ?, ?)""",
                (question_id, card.box, card.due.isoformat(), card.seen, card.correct),
            )
        return card

    def recall_cards(self) -> dict[str, Card]:
        rows = self._read("SELECT question_id, box, due, seen, correct FROM recall_cards")
        return {
            question_id: Card(box, date.fromisoformat(due), seen, correct)
            for question_id, box, due, seen, correct in rows
        }

    def mark_page_read(self, topic_id: str, page: str) -> None:
        """Note a course page as read; a page read again keeps its first time."""
        with self._write() as db:
            now = self._clock()
            self._mark_active(db, now.date())
            db.execute(
                "INSERT OR IGNORE INTO course_pages (topic_id, page, read_at) VALUES (?, ?, ?)",
                (topic_id, page, now.isoformat()),
            )

    def pages_read(self) -> dict[str, set[str]]:
        """The pages read, by topic id."""
        pages: dict[str, set[str]] = {}
        for topic_id, page in self._read("SELECT topic_id, page FROM course_pages"):
            pages.setdefault(topic_id, set()).add(page)
        return pages

    def record_course_test(
        self, kind: CourseTestKind, scores: Mapping[str, tuple[int, int]], *, course: str
    ) -> int:
        """Store a test of the course, with (correct, asked) for each topic; returns the
        test's id."""
        with self._write() as db:
            cursor = db.execute(
                "INSERT INTO course_tests (taken_at, kind, course) VALUES (?, ?, ?)",
                (self._clock().isoformat(), kind, course),
            )
            test_id = cursor.lastrowid
            assert test_id is not None  # set by every INSERT
            db.executemany(
                """INSERT INTO course_test_scores (test_id, topic_id, asked, correct)
                VALUES (?, ?, ?, ?)""",
                [(test_id, topic, asked, correct) for topic, (correct, asked) in scores.items()],
            )
        return test_id

    def course_tests(
        self,
        limit: int = 5,
        *,
        course: str | None = None,
        topic_ids: Container[str] | None = None,
    ) -> list[CourseTestRecord]:
        """The latest course tests, newest first. With course, only that course's tests. With
        topic_ids, each test's scores are cut to those topics, and a test with none of them is
        skipped."""
        with self._lock:
            # By id, not time: the system clock may have been set back.
            tests = self._read(
                """SELECT id, taken_at, kind, course FROM course_tests
                WHERE ?1 IS NULL OR course = ?1 ORDER BY id DESC LIMIT ?2""",
                (course, max(limit, 0) if topic_ids is None else -1),  # -1: no limit
            )
            records: list[CourseTestRecord] = []
            for test_id, taken_at, kind, test_course in tests:
                if len(records) >= limit:
                    break
                rows = self._read(
                    """SELECT topic_id, correct, asked FROM course_test_scores
                    WHERE test_id = ?""",
                    (test_id,),
                )
                scores = {
                    topic: (correct, asked)
                    for topic, correct, asked in rows
                    if topic_ids is None or topic in topic_ids
                }
                if topic_ids is not None and not scores:
                    continue
                taken = datetime.fromisoformat(taken_at)
                records.append(CourseTestRecord(test_id, taken, kind, scores, test_course))
        return records

    def get_flag(self, key: str) -> str | None:
        rows = self._read("SELECT value FROM flags WHERE key = ?", (key,))
        return rows[0][0] if rows else None

    def set_flag(self, key: str, value: str) -> None:
        with self._write() as db:
            db.execute("INSERT OR REPLACE INTO flags (key, value) VALUES (?, ?)", (key, value))

    def stats(
        self,
        *,
        exercise_ids: Container[str] | None = None,
        question_ids: Container[str] | None = None,
    ) -> Stats:
        """The learner's totals. With exercise_ids or question_ids, only those exercises or
        recall cards are counted. The streak counts every day of activity."""
        with self._lock:
            rows = self._read(
                """SELECT id, track, level, solved_without_ai FROM exercises
                WHERE solved_at IS NOT NULL"""
            )
            rows = [row[1:] for row in rows if exercise_ids is None or row[0] in exercise_ids]
            cards = [
                card
                for question_id, card in self.recall_cards().items()
                if question_ids is None or question_id in question_ids
            ]
            streak = self._streak()

        counts: dict[tuple[str, str], list[int]] = {}  # [without AI, with help]
        for track, level, without_ai in rows:
            if track is not None:
                counts.setdefault((track, level), [0, 0])[0 if without_ai else 1] += 1
        without_ai_total = sum(bool(without_ai) for _, _, without_ai in rows)
        return Stats(
            without_ai=without_ai_total,
            with_help=len(rows) - without_ai_total,
            streak=streak,
            by_track_level={key: TrackLevelCount(*pair) for key, pair in counts.items()},
            recall_answered=sum(card.seen for card in cards),
            recall_correct=sum(card.correct for card in cards),
        )

    def _streak(self) -> int:
        """Consecutive active days ending today, or yesterday if today has none yet."""
        active = {date.fromisoformat(day) for (day,) in self._read("SELECT day FROM activity")}
        day = self._clock().date()
        if day not in active:
            day -= timedelta(days=1)
        streak = 0
        while day in active:
            streak += 1
            day -= timedelta(days=1)
        return streak

    def _mark_active(self, db: sqlite3.Connection, day: date) -> None:
        db.execute("INSERT OR IGNORE INTO activity (day) VALUES (?)", (day.isoformat(),))

    def _read(self, sql: str, parameters: tuple[object, ...] = ()) -> list[tuple]:
        with self._lock:
            return self._db.execute(sql, parameters).fetchall()

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """One transaction. IMMEDIATE takes the write lock before anything is read."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
                self._db.execute("COMMIT")
            except BaseException:
                if self._db.in_transaction:
                    self._db.execute("ROLLBACK")
                raise

    def _migrate(self) -> None:
        """Bring the database up to the latest schema version."""
        with self._write() as db:
            (version,) = db.execute("PRAGMA user_version").fetchone()
            for number, statements in enumerate(_MIGRATIONS[version:], start=version + 1):
                for statement in statements:
                    db.execute(statement)
                db.execute(f"PRAGMA user_version = {number}")
