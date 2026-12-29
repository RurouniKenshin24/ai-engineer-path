# Top k most frequent words

Support agents tag every ticket with a few keywords. At the weekly review, the dashboard shows
the k tags used most often that week, so the team can see at a glance what customers were
struggling with.

## Task

Write `top_k_frequent(words, k)`. It returns a list of the `k` words that appear most often in
`words`, each listed once.

- The list is ordered by how many times each word appears, most frequent first.
- Words that appear the same number of times are in alphabetical order, as Python's `<`
  compares strings: uppercase letters come before lowercase ones, so `"Zoom"` comes before
  `"api"`. When a tie runs past the `k`-th place, the alphabetically first words are kept.
- Words are case-sensitive: `"Login"` and `"login"` are different words.
- If `k` is larger than the number of different words, return all of them. If `k` is 0 or
  `words` is empty, return an empty list.

## Examples

```python
top_k_frequent(["refund", "login", "refund", "billing", "login", "refund"], 2)
# ["refund", "login"]

top_k_frequent(["sso", "api", "export", "api", "sso", "export", "mobile"], 2)
# ["api", "export"]    api, export and sso all appear twice

top_k_frequent(["Login", "login", "login"], 5)
# ["login", "Login"]
```

## Constraints

- `words` has at most 20,000 entries, each a non-empty string of at most 30 characters.
- `k` is at least 0.
