# Validate a signup payload

Your signup endpoint receives a JSON body, already decoded into a `dict`. The form on the website
highlights every field that is wrong, so the API has to report all the problems in one response,
not only the first one it finds.

## Task

Write `validate_signup(payload)`. It returns a list of error messages, sorted alphabetically. A
valid payload gives `[]`.

A payload has exactly these three fields, all required:

| Field | A valid value | Message when the value is not valid |
| --- | --- | --- |
| `username` | a string of 3 to 20 characters, each one of `a`–`z`, `0`–`9` or `_` | `username: must be 3 to 20 characters from a-z, 0-9 and _` |
| `email` | a string with exactly one `@`, and at least one dot in the domain (the part after the `@`) | `email: must be a valid email address` |
| `age` | an integer from 13 to 120; `True` and `False` do not count as integers | `age: must be an integer from 13 to 120` |

- A field that is missing gives `<field>: required`, such as `username: required`.
- A field that is present with a wrong value, including `None` or a value of the wrong type,
  gives that field's message from the table.
- Any other field in the payload gives `<field>: not allowed`, such as `is_admin: not allowed`.
- Nothing is trimmed or converted: `" sam "` is not a valid username, and the string `"30"` is
  not a valid age.
- Do not change `payload`.

## Examples

```python
validate_signup({"username": "mira_k", "email": "mira@example.org", "age": 34})
# []

validate_signup({"username": "Jo", "age": "34", "referrer": "ad-12"})
# ["age: must be an integer from 13 to 120",
#  "email: required",
#  "referrer: not allowed",
#  "username: must be 3 to 20 characters from a-z, 0-9 and _"]
```

## Constraints

- A payload has at most 100 fields.
- Field names, and string values, are at most 1,000 characters long.
