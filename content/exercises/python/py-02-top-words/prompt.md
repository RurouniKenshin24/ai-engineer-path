# Most common words

A support team pastes the week's ticket titles into one long string and wants to see which words
come up most, so they know what to write help articles about.

## Task

Write `top_words(text, n)`. It returns the `n` most common words in `text` as a list of
`(word, count)` tuples.

- A word is a run of letters and apostrophes (`'`) that is as long as possible. Every other
  character, such as a space, a digit, `-`, `_` or a full stop, separates words.
- Case does not matter: `Login` and `login` are the same word. Words are returned in lower case.
- An apostrophe is part of the word wherever it stands, so `can't`, `'til` and `users'` are
  words as written.
- The most common word comes first. Words with the same count are in alphabetical order, which
  also decides which of them make it into the first `n`.
- If the text has fewer than `n` different words, return all of them.

## Examples

```python
top_words("Refund late. Refund missing! Card declined, refund?", 3)
# [("refund", 3), ("card", 1), ("declined", 1)]

top_words("Can't log in - can't reset", 10)
# [("can't", 2), ("in", 1), ("log", 1), ("reset", 1)]

top_words("404 !!!", 5)
# []
```

## Constraints

- `text` is ASCII and at most 1,000,000 characters long.
- `n` is 0 or more.
