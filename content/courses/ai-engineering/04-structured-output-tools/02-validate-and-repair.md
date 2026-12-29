# Validate, then repair

A schema-constrained reply is very likely to have the right shape, but a
shape is all it promises. Validate every reply before you act on it, in
four steps, cheapest first:

1. **The stop reason** (topic 2, Calling LLM APIs). A reply cut off at the
   output limit can stop partway through the JSON. A refusal may not follow
   the schema at all: OpenAI reports it in a separate `refusal` field, and
   Anthropic says the refusal message takes precedence over the schema. As
   of December 2026, Anthropic even has a stop reason for the rare reply
   that couldn't be made to match.
2. **Parsing.** `json.loads` fails on cut-off or decorated text.
3. **The shape.** Required fields, types and allowed values. This matters
   most when nothing enforced the schema, and for the keywords your
   provider accepts without enforcing them.
4. **The meaning.** A well-formed order ID can still name no order, and a
   refund can still exceed what was paid. Check values against your own
   data and rules: no schema can.

Google's Gemini docs put it plainly: the output is syntactically valid
JSON, but you should always validate the values in your application.

## One definition, used twice

Define each output type once, and derive both the schema you send and the
validation you run from it. In Python that is usually a
[Pydantic](https://pydantic.dev/docs/validation/latest/concepts/json_schema/)
model: it generates the JSON Schema and parses a reply back into a typed
object, raising an error that lists every problem. As of December 2026,
OpenAI's and Anthropic's Python SDKs accept such a model directly and hand
back the parsed object, and Google's docs use one to make the schema and
check the reply. [Zod](https://zod.dev/) plays the same part in
TypeScript. Without a library, a small validator over a schema subset
does the job, which is what this topic's exercise builds.

## Repairing a reply

Constrained decoding isn't always available: some models and servers lack
it, a schema may use features your provider can't enforce, or the output
may be prose with a JSON block inside. When validation fails, climb a
short ladder:

- **Fix the wrapping locally.** Strip a code fence or the text around the
  object. That is safe because it changes no values.
- **Don't guess at values.** Turning `"two"` into `2`, or dropping a field
  you don't recognise, hides mistakes. If you coerce anything, decide
  which cases in advance and log each one.
- **Ask again, once, with the errors.** Send the failed reply and the
  validation messages back to the model and ask for a corrected version.
  Specific messages, such as "`order_id` is required", tell it exactly
  what to fix.
- **Then stop.** Fall back to another model, a default, or a clear failure
  that a person can review, and cap the attempts so one bad input can't
  loop.

```python
import json


def extract_json(text):
    """Return the outermost JSON object in a reply, ignoring fences."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("no JSON object in the reply")
    return json.loads(text[start : end + 1])


def parse_or_repair(ask, prompt, validate, repairs=1):
    """Call ask(prompt) and validate; re-ask with the errors if needed."""
    reply = ask(prompt)
    for attempt in range(repairs + 1):
        try:
            data = extract_json(reply)
            errors = validate(data)
        except ValueError as error:  # JSONDecodeError is a ValueError
            errors = [str(error)]
        if not errors:
            return data
        if attempt < repairs:
            reply = ask(f"{prompt}\n\nYour reply:\n{reply}\n\n"
                        f"Fix these problems: {'; '.join(errors)}")
    raise ValueError(f"invalid after {repairs} repair(s): {errors}")
```

Count how often each step is needed. A rising rate of repairs is an early
sign that a prompt, a schema or a model version changed for the worse, and
it belongs in your evals (topic 14, Evals and LLMOps).

## Does the format cost quality?

Possibly. One 2024 study found that strict format constraints lowered
models' accuracy on reasoning tasks
([Tam et al.](https://arxiv.org/abs/2408.02442)). Results vary by model
and task, so measure on your own cases. Reasoning models think before
they answer, and on some APIs the schema governs only the final output:
Anthropic's docs say its schema doesn't constrain the model's thinking.

Sources: [Anthropic structured outputs troubleshooting](https://platform.claude.com/docs/en/build-with-claude/structured-outputs/troubleshooting),
[OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Gemini structured output](https://aistudio.google.com/docs/structured-output?generate-content=true).
