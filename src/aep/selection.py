"""Which exercise comes next, and the level the learner is at in each track.

Pure functions. `solved` maps exercise id to "solved without AI"; an id that is
not in it is unsolved.
"""

from collections.abc import Mapping, Sequence

from aep.content import LEVELS, ContentBundle, Exercise, Level

TRACK_ORDER: tuple[str, ...] = ("python", "algorithms", "practical")
PROMOTE_AFTER = 2


def current_level(track: str, exercises: Sequence[Exercise], solved: Mapping[str, bool]) -> Level:
    """The first level not yet passed: too few solved without AI, and some still unsolved."""
    for level in LEVELS[:-1]:
        ids = [e.id for e in exercises if e.meta.track == track and e.meta.level == level]
        without_ai = sum(solved.get(id, False) for id in ids)
        if without_ai < PROMOTE_AFTER and any(id not in solved for id in ids):
            return level
    return LEVELS[-1]


def pick_next(
    content: ContentBundle,
    solved: Mapping[str, bool],
    started: set[str],
    *,
    track: str | None = None,
    level: Level | None = None,
    exclude: frozenset[str] = frozenset(),
) -> Exercise | None:
    """The next unsolved exercise, or None when there is nothing left to offer."""
    exercises = list(content.exercises.values())
    if track is not None:
        tracks = [track]
    else:
        solved_tracks = [e.meta.track for e in exercises if e.id in solved]
        tracks = sorted(TRACK_ORDER, key=solved_tracks.count)

    for name in tracks:
        candidates = [
            e
            for e in exercises
            if e.meta.track == name and e.id not in solved and e.id not in exclude
        ]
        if level is not None:
            levels: tuple[Level, ...] = (level,)
        else:
            start = LEVELS.index(current_level(name, exercises, solved))
            # This level, then the harder ones, then the easier ones, nearest first.
            levels = LEVELS[start:] + LEVELS[:start][::-1]
        for wanted in levels:
            matches = [e for e in candidates if e.meta.level == wanted]
            if matches:
                return min(matches, key=lambda e: (e.id in started, e.id))
    return None
