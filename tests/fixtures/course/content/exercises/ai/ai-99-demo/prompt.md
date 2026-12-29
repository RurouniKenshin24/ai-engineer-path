# Count shared words

A search box scores each passage by the words it shares with the question.

## Task

Write `shared_words(question, passage)` that returns how many different words appear in both
texts, ignoring case.

## Examples

- `shared_words("red apple", "An apple a day")` returns `1`
- `shared_words("Red red", "red")` returns `1`

## Constraints

- Words are separated by whitespace.
