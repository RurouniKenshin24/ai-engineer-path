# Balanced brackets

The docs site lets people paste code snippets into a form, and one snippet with a missing or
stray bracket breaks the syntax highlighting for the rest of the page. Before a snippet is
saved, the form should check that its brackets line up.

## Task

Write `is_balanced(text)`. It returns `True` if the brackets in `text` are balanced and `False`
otherwise.

- There are three kinds of bracket: `()`, `[]` and `{}`. Every other character is ignored,
  including `<`, `>` and quotes. A bracket inside quotes still counts.
- The brackets are balanced when each closing bracket closes the most recently opened bracket
  that is still open, that bracket is of the same kind, and no bracket is left open at the end.
- Text without brackets, including the empty string, is balanced.

## Examples

```python
is_balanced('render(items[0], {"size": 3})')
# True

is_balanced("[(])")
# False    the ] arrives while ( is the most recently opened bracket

is_balanced("total) + (tax")
# False    the ) comes before any ( is open

is_balanced("")
# True
```

## Constraints

- `text` has at most 210,000 characters.
