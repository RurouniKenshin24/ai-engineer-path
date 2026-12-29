# What frameworks do

A provider's SDK sends one request and returns one response. A real
feature needs more around that call: a prompt template, a parser for the
reply, retries and a backup model, streaming, tools, a record of every
step, and for retrieval, code to load, split and search documents. LLM
frameworks package those pieces behind shared interfaces. Three of the
best known, as examples among several (as of December 2026):

- **LangChain** offers one interface to chat models from many providers,
  with prompt templates, output parsers and tools. Its core composes any
  of these with `|`. Since version 1.0, released in October 2025, it
  centres on a ready-made agent loop, `create_agent`, which runs on
  LangGraph.
- **LangGraph** works at a lower level. You describe a workflow as a graph
  of nodes that read and update a shared state, and it checkpoints that
  state, so a long run can pause for a person's approval, or fail, and
  then resume where it stopped. It doesn't require LangChain.
- **LlamaIndex** started on the data side: connectors that load documents,
  indexes and vector stores, and query engines that retrieve and answer
  over them, with agents and event-driven workflows built on top.

Others take other angles. Haystack builds retrieval and agents from
pipelines of components; DSPy writes and tunes prompts for you from
examples and a scoring function; and the big model providers ship agent
SDKs of their own (topic 12, Agent harnesses).

## What `|` hides

In LangChain, a chain reads as data flowing left to right:

```python
# LangChain with langchain-core 1.x, as of December 2026
chain = prompt | model | parser
safe = chain.with_fallbacks([prompt | backup | parser])
label = safe.invoke({"ticket": ticket})
```

Each part is a runnable: something that takes one input and returns one
output. `|` builds a sequence that feeds each output to the next part, and
a sequence is a runnable too, so it has the same methods as its parts:
`invoke` for one input, `batch` for many, `stream` for output as it
arrives, and wrappers such as `with_retry` and `with_fallbacks`. That
shared interface is most of the value. Whatever a chain holds, it is
called, retried, streamed and traced the same way.

Without a framework, the same feature is a short function. Here `render`
fills the template, and `parse_json` raises a `ValueError` on a reply that
isn't JSON:

```python
def triage(ticket, models):
    """Try each model in turn; return the first reply that parses."""
    messages = render(TEMPLATE, ticket=ticket)
    errors = []
    for call in models:  # the main model first, then backups
        try:
            return parse_json(call(messages))
        except (TimeoutError, ValueError) as error:
            errors.append(error)
    raise RuntimeError(f"no model gave a usable reply: {errors}")
```

Neither version is wrong. The plain one shows every request and every
rule in a dozen lines you can step through in a debugger. The framework
one is quicker to write once its parts exist, and gains batching,
streaming and tracing without new code. This topic's exercise builds `|`
and a fallback from scratch, so that the framework version holds no
mysteries.

## Where the fallback goes

Look at what `with_fallbacks` wraps above: the whole chain, not just the
model. A timeout and a reply that won't parse both send the request to the
backup, which starts again from the same input. Wrap only the model, and
an unparseable reply from it passes straight to the parser and fails
there. As of December 2026, Haystack's `FallbackChatGenerator` is one such
wrapper: it tries chat models in turn until one answers, so a reply that
later fails to parse never reaches the next model. Ask the same of any
framework's retry or fallback feature: which exceptions does it catch,
around which steps, and how many requests can one call make in the worst
case? As topic 2, Calling LLM APIs, showed, retries in two layers
multiply.

Sources: [LangChain overview](https://docs.langchain.com/oss/python/langchain/overview),
[LangChain 1.0 announcement](https://www.langchain.com/blog/langchain-langgraph-1dot0),
[Runnable reference](https://reference.langchain.com/python/langchain-core/runnables/base/Runnable),
[LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview),
[LlamaIndex](https://developers.llamaindex.ai/python/framework/),
[Haystack](https://docs.haystack.deepset.ai/docs/intro),
[FallbackChatGenerator](https://docs.haystack.deepset.ai/docs/fallbackchatgenerator),
[DSPy](https://dspy.ai/).
