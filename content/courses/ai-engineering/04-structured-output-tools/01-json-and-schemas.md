# JSON output and schemas

When code reads a model's reply, the reply needs a fixed shape: the fields
your code expects, with the types it expects. There are three ways to ask
for one, and each promises more than the last.

## Three levels of promise

- **Ask in the prompt.** Describe the format and show an example (topic 3,
  Prompt engineering). It usually works, but nothing enforces it: the reply
  may wrap the JSON in prose or a code fence, leave out a field or put a
  number in quotes.
- **JSON mode.** The API makes the reply valid JSON, but any JSON: it
  checks the syntax, not the fields. OpenAI's `json_object` format and
  Ollama's `"json"` format are examples. As of December 2026, OpenAI's docs
  present structured outputs as the evolution of JSON mode and recommend
  them where supported, and its API rejects a JSON mode request whose
  context never mentions JSON.
- **Schema-constrained output,** often called structured outputs. You send
  a JSON Schema with the request, and the reply follows it.

How can a model be held to a schema? Typically, the server turns the
schema into a grammar and, at each step, rules out every token that would
break it, so the model can only pick tokens that keep the output valid.
This is constrained decoding
([Willard and Louf](https://arxiv.org/abs/2307.09702) describe one
method), and open-source servers such as
[vLLM](https://docs.vllm.ai/en/latest/features/structured_outputs/) and
[Ollama](https://docs.ollama.com/capabilities/structured-outputs) offer it
too. The first request with a new schema can be slower while it compiles,
as OpenAI and Anthropic note.

## A schema

[JSON Schema](https://json-schema.org/understanding-json-schema/reference)
is the shared vocabulary. Most providers accept a subset of it:

```python
TICKET = {
    "type": "object",
    "properties": {
        "category": {
            "type": "string",
            "enum": ["billing", "delivery", "account", "other"],
        },
        "order_id": {
            "type": ["string", "null"],
            "description": "Such as A-1001; null if none is given",
        },
        "urgent": {"type": "boolean"},
    },
    "required": ["category", "order_id", "urgent"],
    "additionalProperties": False,
}
```

The model reads the descriptions, so they steer the values as well as
document them. Two JSON Schema defaults surprise people: a property is
optional unless `required` lists it, and keys you never declared are
allowed unless `additionalProperties` is false. Strict modes want both
closed: OpenAI's requires every field to be listed in `required`, with an
optional value written as a union with `null`, as `order_id` is here, and
Anthropic advises the same pattern because otherwise the model may skip
the field or make up a value.

## The request, three ways

As of December 2026, with `schema` a dict like `TICKET`:

```python
def chat_completions_format(schema):
    """OpenAI Chat Completions; Responses puts it in text.format."""
    return {"response_format": {
        "type": "json_schema",
        "json_schema": {"name": "ticket", "schema": schema,
                        "strict": True},
    }}


def anthropic_format(schema):
    """Anthropic Messages."""
    return {"output_config": {
        "format": {"type": "json_schema", "schema": schema},
    }}


def gemini_format(schema):
    """Gemini generateContent: inside generationConfig."""
    return {"generationConfig": {"responseFormat": {
        "text": {"mimeType": "APPLICATION_JSON", "schema": schema},
    }}}
```

Gemini's SDK examples use `responseMimeType` with `responseJsonSchema`
instead. Each provider supports a different subset of the standard. Some
keywords are rejected with an error, and some are accepted but not
enforced: Anthropic doesn't enforce string lengths, and Gemini ignores
`allOf` and any keyword outside its supported list. Check the subset before
you rely on a constraint.

Finally, read values by key, never by position. OpenAI and Gemini
generally keep the schema's key order, but Anthropic keeps it only for
required fields, so code that assumes an order can break when you change
provider.

Docs: [OpenAI structured outputs](https://developers.openai.com/api/docs/guides/structured-outputs),
[Anthropic structured outputs](https://platform.claude.com/docs/en/build-with-claude/structured-outputs),
[Gemini structured output](https://aistudio.google.com/docs/structured-output?generate-content=true).
