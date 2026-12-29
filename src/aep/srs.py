"""Leitner spaced repetition. Pure: the caller passes `today` in."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta

# Days until a question in each box is due again.
INTERVAL_DAYS = {1: 1, 2: 3, 3: 7, 4: 14, 5: 30}
TOP_BOX = max(INTERVAL_DAYS)


@dataclass(frozen=True)
class Card:
    box: int  # 1..5
    due: date
    seen: int
    correct: int


def review(card: Card | None, correct: bool, today: date) -> Card:
    """Return the card after one answer. `card` is None for a question never seen.

    A right answer to a card that isn't due yet (a quiz or test asks every question) counts,
    but leaves its box and due date: answering again early doesn't push it further out.
    """
    box, seen, right = (card.box, card.seen, card.correct) if card else (0, 0, 0)
    if not correct:
        # Due today, so a missed question comes back in the next round.
        return Card(box=1, due=today, seen=seen + 1, correct=right)
    if card is not None and card.due > today:
        return Card(box=box, due=card.due, seen=seen + 1, correct=right + 1)
    box = min(TOP_BOX, box + 1)
    due = today + timedelta(days=INTERVAL_DAYS[box])
    return Card(box=box, due=due, seen=seen + 1, correct=right + 1)


def pick_questions(
    question_ids: Sequence[str], cards: Mapping[str, Card], today: date, limit: int
) -> list[str]:
    """Pick up to `limit` ids: due cards first, then unseen ones. Never cards not yet due."""
    due = sorted(
        (qid for qid in question_ids if qid in cards and cards[qid].due <= today),
        key=lambda qid: (cards[qid].due, cards[qid].box, qid),
    )
    unseen = [qid for qid in question_ids if qid not in cards]
    return (due + unseen)[: max(limit, 0)]
