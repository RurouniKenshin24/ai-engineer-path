# Defining tools

Tool use, also called function calling, lets a model ask your code to do
something: look up an order, query a table, send a message. You describe
the tools in the request. When the model decides that one would help, its
reply holds a structured call, a tool name and arguments as JSON, instead
of, or as well as, text. The model runs nothing. Your application decides
whether to run the call, runs it and sends back the result (page 4).

Providers also offer built-in tools, such as web search and code
execution, that run on their own servers; OpenAI, Anthropic and Google all
have some. This topic is about the tools you define and run yourself.

## A definition has three parts

- **A name** that the model uses in its calls, such as `get_order`.
- **A description:** what the tool does, when to use it and when not to,
  what it returns, and what it can't do.
- **A JSON Schema** for the arguments (page 1), with a description for
  each parameter.

The same three parts appear everywhere, in different wrappers. As of
December 2026, with `schema` an object schema:

```python
DESC = "Look up one order by its ID. Returns status and items."


def openai_chat_tool(schema):
    """Chat Completions; the Responses API drops the inner level."""
    return {"type": "function", "function": {
        "name": "get_order", "description": DESC,
        "parameters": schema, "strict": True,
    }}


def anthropic_tool(schema):
    return {"name": "get_order", "description": DESC,
            "input_schema": schema, "strict": True}


def gemini_tools(schema):
    """generateContent: one entry can declare many functions."""
    return {"functionDeclarations": [
        {"name": "get_order", "description": DESC,
         # JSON Schema; "parameters" takes an OpenAPI-style subset
         "parametersJsonSchema": schema},
    ]}
```

Setting `strict` asks the API to hold the arguments to the schema with the
same constrained decoding as page 1; Gemini's equivalent is its `VALIDATED`
calling mode. Without it, the model usually follows the schema but may not:
OpenAI's reference warns that arguments may be invalid JSON or include
parameters you never defined. As of December 2026, OpenAI's Chat
Completions API is non-strict unless you ask, while its Responses API makes
a schema strict when it can. Model Context Protocol servers describe their
tools with the same three parts, as `name`, `description` and
`inputSchema` (topic 13, Agent skills and MCP).

## Writing tools that models use well

- **The description is the main lever.** Write it for a new colleague who
  can't ask questions: units, formats, edge cases, and which of two
  similar tools to pick. Anthropic's docs call detailed descriptions by far
  the most important factor in tool performance.
- **Make bad calls impossible to express.** Use enums for closed sets and
  clear types, and keep the arguments flat.
- **Offer few tools, each clearly different.** The more there are, the
  harder the choice. As of December 2026, OpenAI's guide suggests fewer
  than 20 at a time, and Gemini's 10 to 20.
- **Return only what the model needs** to take its next step, with stable
  IDs it can pass to the next call.
- **Remember the cost.** Definitions travel with every request and count
  as input tokens, and some APIs add a hidden instruction block when tools
  are present: a few hundred tokens per request at Anthropic as of
  December 2026, depending on the model.

## Choosing whether a tool is called

A tool choice setting decides whether the model may call tools. The
common options: let the model decide (usually the default with tools),
require some tool call, require a named tool, or allow none. OpenAI calls
them `auto`, `required`, a named function and `none`; Anthropic's
`tool_choice` uses `auto`, `any`, `tool` and `none`; Gemini's
`functionCallingConfig` modes are `AUTO`, `ANY`, `VALIDATED` and `NONE`.

Forcing a named tool was once a common way to get structured output.
Today, schema-constrained output (page 1) is the direct route, and some
models no longer accept a forced call: as of December 2026, Anthropic's
newest models reject one with an error, and Anthropic's docs point to
strict tools or structured outputs instead.

Docs: [OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling),
[Anthropic define tools](https://platform.claude.com/docs/en/agents-and-tools/tool-use/define-tools),
[Gemini function calling](https://aistudio.google.com/docs/function-calling?generate-content=true).
