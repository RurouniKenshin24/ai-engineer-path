# Group log lines by status

Your team's edge proxy writes one short line per request: the HTTP method, the path and the
status code, such as `GET /checkout 502`. During an incident you want a quick answer to
"which paths returned which status?".

## Task

Write `group_by_status(lines)`. It takes a list of log lines and returns a dict that maps each
status code, as an `int`, to the list of paths that returned it.

- Fields are separated by whitespace. Whitespace at the start or end of a line, including a
  line ending such as `\n`, is ignored.
- A line is malformed if it does not have exactly three fields, or if its third field is not an
  integer (for example `OK` or `2.5`). Skip malformed lines.
- The method is not checked.
- Within each status, paths keep the order of their lines in the input. A path that appears
  several times is listed every time.
- A status appears in the result only if at least one valid line has it. The order of the keys
  does not matter.

## Examples

```python
group_by_status(["GET /home 200", "POST /login 401", "GET /cart 200"])
# {200: ["/home", "/cart"], 401: ["/login"]}

group_by_status(["GET /health 200", "GET /health 200", "timeout", "GET /admin forbidden"])
# {200: ["/health", "/health"]}

group_by_status([])
# {}
```

## Constraints

- `lines` has at most 100,000 entries, each at most 2,000 characters long.
