# Eval harness

Your team's support bot answers questions about prices, refunds and accounts. Someone has
rewritten its prompt to sound friendlier. Before it ships, run the old and the new version over
the same fixed cases, grade every reply the same way, and see whether anything got worse. One
overall pass rate can hide a prompt that helps greetings and breaks billing, so the harness
reports a pass rate per tag and flags the tags that dropped by more than the noise you
tolerate. A check like this can fail a build in continuous integration.

The app under test is any function that takes the user's message and returns the bot's reply.
In the tests it is a fake with scripted replies, so no model or key is needed.

## Task

Each case is a dict with an `"id"`, an `"input"` (the user's message), `"tags"` (a list of
strings, possibly empty) and exactly one of two ways to grade it:

- `"expected"`: the one right answer, for short, factual replies such as a price or a label.
- `"rubric"`: a list of criteria, for free text that can be right in many wordings.

Write these five functions:

- `exact_match(output, expected)` returns `True` if the two strings are equal once both are
  stripped of whitespace at the ends and compared without regard to case, with
  `str.casefold()`. Nothing else is forgiven: `"Paris."` doesn't match `"Paris"`.
- `rubric_score(output, rubric)` returns the share of the rubric's criteria that `output`
  meets, as a float from 0.0 to 1.0, not rounded. Each criterion is a `(check, value)` pair:
  - `("includes", text)`: `text` appears somewhere in `output`, ignoring case. It may start or
    end inside a word.
  - `("excludes", text)`: `text` appears nowhere in `output`, ignoring case.
  - `("max_words", n)`: `output` has at most `n` words, counted with `output.split()`.

  Raise `ValueError` if the rubric is empty or a check is none of these three.
- `run_cases(app, cases)` calls `app` once per case, in order, with the case's `"input"`, and
  returns a list with one new dict per case:
  - `"id"` and `"tags"`, copied from the case;
  - `"output"`, the app's reply, unchanged;
  - `"score"`: for a case with `"expected"`, 1.0 if `exact_match` says the reply matches,
    otherwise 0.0; for a case with `"rubric"`, `rubric_score` of the reply;
  - `"passed"`: `True` only when the score is 1.0;
  - `"error"`: `None`.

  A model call can time out or fail, and one failure mustn't stop the run. If `app` raises an
  `Exception`, that case gets `"output"` `None`, `"score"` 0.0, `"passed"` `False` and, as
  `"error"`, the exception's class name, such as `"TimeoutError"`. Then go on with the next
  case. Catch only exceptions derived from `Exception`, and only from `app`: a
  `KeyboardInterrupt` must still stop the run, and a broken rubric is a bug in your eval set,
  not a failed answer, so its `ValueError` must still reach you.
- `pass_rate_by_tag(results)` returns a dict that maps each tag to the share of the results
  with that tag that passed, not rounded. A result counts once under each of its tags, and a
  result with no tags counts under none. No tagged results give `{}`.
- `regressions(before, after, tolerance)` takes two dicts of pass rates by tag, as
  `pass_rate_by_tag` returns them for two runs, and returns the tags whose rate fell by more
  than `tolerance`, sorted alphabetically. Compare only tags that appear in both. A tag
  regressed when `before[tag] - after[tag] > tolerance`: a drop of exactly `tolerance` is not
  a regression, and a rise never is.

## Examples

```python
exact_match("  paris\n", "Paris")  # True
exact_match("Paris.", "Paris")     # False

rubric = [("includes", "30 days"), ("excludes", "guarantee"), ("max_words", 25)]
rubric_score("You can ask for a refund within 30 days.", rubric)       # 1.0
rubric_score("Good news! We guarantee a refund within 30 days.", rubric)
# 0.6666666666666666: "guarantee" appears, so 2 of the 3 criteria are met
```

```python
cases = [
    {"id": "price", "input": "How much is Pro?", "tags": ["billing"],
     "expected": "$12"},
    {"id": "refund", "input": "Can I get my money back?",
     "tags": ["billing", "policy"], "rubric": rubric},
]


def app(text):
    if text == "How much is Pro?":
        return "The Pro plan costs $12 a month."
    raise TimeoutError("the model took too long")


run_cases(app, cases)
# [{"id": "price", "tags": ["billing"],
#   "output": "The Pro plan costs $12 a month.",
#   "score": 0.0, "passed": False, "error": None},
#  {"id": "refund", "tags": ["billing", "policy"], "output": None,
#   "score": 0.0, "passed": False, "error": "TimeoutError"}]
```

```python
results = [
    {"tags": ["billing"], "passed": True},
    {"tags": ["billing", "policy"], "passed": False},
    {"tags": [], "passed": False},
]
pass_rate_by_tag(results)  # {"billing": 0.5, "policy": 0.0}

before = {"billing": 1.0, "account": 0.75, "policy": 1.0}
after = {"billing": 0.25, "account": 0.75, "policy": 0.5, "new": 0.0}
regressions(before, after, tolerance=0.125)  # ["billing", "policy"]
regressions(before, after, tolerance=0.5)    # ["billing"]: policy fell by exactly 0.5
```

The results above show only the keys that `pass_rate_by_tag` reads; real ones have all six.

## Constraints

- At most 1,000 cases and 100 criteria per rubric. A case's tags are distinct. Every
  `"includes"` and `"excludes"` value is a string, and every `"max_words"` value an integer of
  at least 0.
- `app` returns a string whenever it doesn't raise. `tolerance` is from 0.0 to 1.0.
- The tests use rates such as 0.75 that a float holds exactly. A real gate would round each
  drop, say to 9 places, before comparing it with the tolerance, since `0.8 - 0.7` is a little
  more than 0.1.
