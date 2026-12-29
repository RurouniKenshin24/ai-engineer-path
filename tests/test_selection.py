from pathlib import Path

import pytest

from aep.content import ContentBundle, Exercise, ExerciseMeta
from aep.selection import current_level, pick_next


def make_ex(id, track, level):
    meta = ExerciseMeta(id=id, title=id, track=track, pattern="p", level=level, est_minutes=5)
    return Exercise(meta=meta, dir=Path("unused"))


def make_bundle(*exercises):
    return ContentBundle(exercises={e.id: e for e in exercises}, recall={}, resources={})


@pytest.fixture
def bundle():
    """Three exercises per level in the python track, listed hardest first."""
    return make_bundle(
        *(
            make_ex(f"py-{number:02d}-x", "python", level)
            for number, level in enumerate(["hard"] * 3 + ["medium"] * 3 + ["easy"] * 3, start=1)
        )
    )


def ids_at(bundle, level):
    return sorted(e.id for e in bundle.exercises.values() if e.meta.level == level)


def level_of(bundle, solved):
    return current_level("python", list(bundle.exercises.values()), solved)


def test_new_learner_starts_easy(bundle):
    assert pick_next(bundle, {}, set()).meta.level == "easy"


def test_moves_up_after_two_solved_without_ai(bundle):
    first, second = ids_at(bundle, "easy")[:2]
    assert level_of(bundle, {first: True}) == "easy"
    solved = {first: True, second: True}
    assert level_of(bundle, solved) == "medium"
    assert pick_next(bundle, solved, set()).meta.level == "medium"


def test_solves_with_help_do_not_promote(bundle):
    first, second = ids_at(bundle, "easy")[:2]
    solved = {first: False, second: False}
    assert level_of(bundle, solved) == "easy"
    assert pick_next(bundle, solved, set()).id == ids_at(bundle, "easy")[2]


def test_moves_up_when_level_exhausted(bundle):
    solved = dict.fromkeys(ids_at(bundle, "easy"), False)
    assert level_of(bundle, solved) == "medium"
    solved |= dict.fromkeys(ids_at(bundle, "medium"), False)
    assert level_of(bundle, solved) == "hard"


def test_level_stops_at_hard(bundle):
    assert level_of(bundle, dict.fromkeys(bundle.exercises, True)) == "hard"


def test_other_tracks_do_not_count_towards_level():
    bundle = make_bundle(
        make_ex("py-01-x", "python", "easy"),
        make_ex("al-01-x", "algorithms", "easy"),
        make_ex("al-02-x", "algorithms", "easy"),
    )
    assert level_of(bundle, {"al-01-x": True, "al-02-x": True}) == "easy"


def test_forced_level_is_respected(bundle):
    assert pick_next(bundle, {}, set(), level="hard").meta.level == "hard"
    solved = dict.fromkeys(ids_at(bundle, "hard"), True)
    assert pick_next(bundle, solved, set(), level="hard") is None


def test_falls_back_to_higher_levels_first(bundle):
    easy = frozenset(ids_at(bundle, "easy"))
    assert pick_next(bundle, {}, set(), exclude=easy).meta.level == "medium"
    not_hard = easy | frozenset(ids_at(bundle, "medium"))
    assert pick_next(bundle, {}, set(), exclude=not_hard).meta.level == "hard"


def test_falls_back_to_nearest_lower_level(bundle):
    solved = dict.fromkeys(ids_at(bundle, "easy")[:2] + ids_at(bundle, "medium")[:2], True)
    hard = frozenset(ids_at(bundle, "hard"))
    assert level_of(bundle, solved) == "hard"
    assert pick_next(bundle, solved, set(), exclude=hard).meta.level == "medium"


def test_track_with_fewest_solved_goes_first():
    bundle = make_bundle(
        make_ex("py-01-x", "python", "easy"),
        make_ex("py-02-x", "python", "easy"),
        make_ex("al-01-x", "algorithms", "easy"),
        make_ex("al-02-x", "algorithms", "easy"),
        make_ex("pt-01-x", "practical", "easy"),
    )
    # A tie keeps TRACK_ORDER.
    assert pick_next(bundle, {}, set()).id == "py-01-x"
    # Solves with help count too.
    assert pick_next(bundle, {"py-01-x": False}, set()).id == "al-01-x"
    assert pick_next(bundle, {"py-01-x": True, "al-01-x": True}, set()).id == "pt-01-x"


def test_requested_track_wins_over_ordering():
    bundle = make_bundle(
        make_ex("py-01-x", "python", "easy"),
        make_ex("pt-01-x", "practical", "easy"),
    )
    assert pick_next(bundle, {}, set(), track="practical").id == "pt-01-x"
    assert pick_next(bundle, {"pt-01-x": True}, set(), track="practical") is None


def test_exhausted_track_is_skipped():
    bundle = make_bundle(
        make_ex("py-01-x", "python", "easy"),
        make_ex("al-01-x", "algorithms", "easy"),
    )
    assert pick_next(bundle, {}, set(), exclude=frozenset({"py-01-x"})).id == "al-01-x"


def test_prefers_not_started(bundle):
    first, second, third = ids_at(bundle, "easy")
    assert pick_next(bundle, {}, set()).id == first
    assert pick_next(bundle, {}, {first}).id == second
    assert pick_next(bundle, {}, {first, second, third}).id == first


def test_returns_none_when_everything_solved(bundle):
    assert pick_next(bundle, dict.fromkeys(bundle.exercises, True), set()) is None
