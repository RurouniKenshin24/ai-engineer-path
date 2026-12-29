def shared_words(question: str, passage: str) -> int:
    """Return how many different words both texts have, ignoring case."""
    return len(set(question.casefold().split()) & set(passage.casefold().split()))
