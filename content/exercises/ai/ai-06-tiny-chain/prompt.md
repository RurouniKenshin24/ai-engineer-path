# A tiny chain

Your team's support tool sorts tickets with a model. Each request goes through the same three
stages: a prompt template turns the ticket into chat messages, a model turns the messages into a
reply, and a parser turns the reply into data your code can use. Sometimes the model times out,
and sometimes it answers in prose instead of JSON. When either happens, the tool should try a
second model, perhaps a hosted one when the first runs on your own machine, before it gives up.

Frameworks package this pattern. In LangChain, for example, `prompt | model | parser` builds a
chain whose parts each take one input and return one output, and `with_fallbacks` wraps a chain so
that another one runs when it fails (as of December 2026). There is no magic underneath: an
object that overloads Python's `|` operator, and a `try` block. You will build both with the
standard library, to see what a framework does for you and what it hides.

## Task

The starter gives you `ParseError(message, text)`, a `ValueError` whose `text` is the reply that
could not be parsed; use it as it is.

Write the class `Step`. `Step(fn, name=None)` wraps any callable that takes one argument, and
`step.invoke(value)` returns `fn(value)`.

- `name` defaults to `fn.__name__`. A callable with no `__name__`, such as an object with a
  `__call__` method, takes its class's name, `type(fn).__name__`. A `fn` that can't be called
  raises `TypeError`.
- `a | b` returns a new `Step` that runs `a`, then runs `b` on `a`'s output. Its name is
  `a.name + " | " + b.name`, so `a | b | c` is named `"add_one | double | square"` however
  the parts are grouped.
- Either side of `|` may be a plain callable, which becomes a `Step` first, so
  `step | parse_json` and `str.strip | step` both work. That needs `__ror__` as well as
  `__or__`. For anything else, such as a number or a string, return `NotImplemented`, and
  Python raises `TypeError`.
- `|` never changes `a` or `b`, so a step can be reused in several chains. Each part runs once
  per `invoke`. An exception from any part comes out unchanged, and the parts after it don't
  run.

Write `prompt(template, system=None)`. It returns a `Step` named `"prompt"` that takes a dict of
variables and returns a new list of chat messages:

- The user message's content is `template.format_map(variables)`. Fields look like `{ticket}`,
  and doubled braces stand for literal ones, so a JSON example in a template is written
  `{{"label": "bug"}}`. Values are turned into text as `str.format` does and are inserted as
  they are: a value that contains `{team}` is not filled again. Extra variables are ignored,
  and a missing one raises `KeyError`. Don't change the dict.
- If `system` is given, a system message with that text comes first. It is sent as it is,
  not treated as a template.

```python
[{"role": "system", "content": "You sort support tickets."},
 {"role": "user", "content": "Sort this ticket: Search is broken."}]
```

Write `parse_json(text)`. It returns the JSON object in a model's reply, as a dict.

- Whitespace around the reply is ignored.
- Models often wrap JSON in a Markdown code fence. If the reply starts with three backticks,
  drop its first line, whatever tag follows the backticks (`json`, `JSON` or none), and drop a
  closing fence at the end if there is one. A reply cut off before its closing fence may still
  hold complete JSON.
- Nothing else is removed: text before or after the JSON, before the opening fence or after the
  closing one makes the reply invalid.
- If what is left is not valid JSON, raise `ParseError("reply is not valid JSON", text)`. If it
  is valid JSON but not an object (a list, a string, a number or `null`), raise
  `ParseError("reply is not a JSON object", text)`. In both, `text` is the whole reply,
  unchanged and with its surrounding whitespace, so that it can be logged.

This parser is stricter on purpose than a repair step that cuts out the outermost `{...}`, like
`extract_json` in topic 4, Structured output and tool use. Cutting out the object is a safe fix
when you then validate and ask the same model again. This chain has no repair step, so the parser
decides when the fallback runs: a reply wrapped in chat suggests the model ignored "JSON only",
and the backup model gets its turn.

Write `with_fallback(primary, fallback, *, on=(Exception,))`. It returns a `Step` that runs
`primary`, and if that raises, runs `fallback` on the same input and returns its result.

- Only an exception that is an instance of a class in `on` falls back. Any other is raised at
  once, unchanged, and `fallback` is not called. The default, `Exception`, leaves out
  `KeyboardInterrupt` and `SystemExit`, which should always stop the program.
- If `fallback` fails too, its own exception is raised, and the primary's exception must stay
  attached to it as `__context__`, so a log shows both. Python does that for you when you call
  `fallback` inside the `except` block.
- Either argument may be a `Step` or a plain callable; anything else raises `TypeError` when
  `with_fallback` is called. The name is `"with_fallback(" + primary.name + ", " +
  fallback.name + ")"`.

Where you put the fallback matters. Wrapped around the model alone, it catches a timeout. Wrapped
around `model | parse_json`, it also catches a reply that won't parse, and the backup model
starts again from the same messages.

## Examples

```python
def add_one(x):
    return x + 1

def double(x):
    return x * 2

chain = Step(add_one) | double
chain.invoke(3)    # 8: (3 + 1) * 2
chain.name         # "add_one | double"
(str.strip | Step(str.upper)).invoke("  ok ")  # "OK"
Step(add_one) | 5  # raises TypeError
```

```python
parse_json('```json\n{"label": "bug"}\n```')  # {"label": "bug"}
parse_json('[1, 2]')         # raises ParseError: reply is not a JSON object
parse_json('Sure! A bug.')   # raises ParseError: reply is not valid JSON
```

```python
def local_model(messages):
    raise TimeoutError("no reply in 30 s")

def hosted_model(messages):
    return '{"label": "bug"}'

triage = prompt(
    "Sort this ticket. Reply with JSON such as {{\"label\": \"bug\"}}.\n\n{ticket}",
    system="You sort support tickets.",
) | with_fallback(Step(local_model) | parse_json, Step(hosted_model) | parse_json)

triage.invoke({"ticket": "Search is broken."})  # {"label": "bug"}
triage.name
# "prompt | with_fallback(local_model | parse_json, hosted_model | parse_json)"
```

## Constraints

- A chain has at most 50 steps.
- `template` uses only named fields such as `{ticket}`, and doubled braces; `system`, if
  given, is a non-empty string.
- A reply is a string of at most 100,000 characters. A fenced reply has its opening fence on a
  line of its own.
