# Framework or plain SDK

Interviewers often ask whether you would use a framework for a feature.
They want reasons, not loyalty, and the honest answer depends on what you
would otherwise have to build yourself.

## When a framework helps

- **You need many integrations.** Loaders for twenty document formats,
  several vector stores, or a dozen model providers behind one interface
  are tedious to write and to keep working. Frameworks have them already.
- **You need machinery that is hard to get right.** An agent that runs
  for hours, pauses for a manager's approval and carries on after a server
  restart needs its state saved at every step and a way to resume from it.
  A graph runtime such as LangGraph, or a durable workflow engine such as
  Temporal, gives you that; building it yourself is easy to underestimate.
- **You are exploring.** In a prototype, or when comparing retrieval
  methods, swapping a component in a line or two saves days.
- **Your team already shares one.** Common building blocks, tracing and
  habits are worth something.

## What it costs

- **A request you didn't write.** A framework may add instructions,
  formatting, retries or timeouts of its own. When an answer is wrong, you
  need the exact request that was sent, so make sure you can log it.
- **Retries in two places.** A framework's retry around an SDK that
  already retries multiplies the attempts (topic 2, Calling LLM APIs).
  Keep one layer.
- **Churn.** These libraries move fast. LangChain reached 1.0 in October
  2025, three years after its first release, and moved much of its older
  API into a separate `langchain-classic` package, so many tutorials no
  longer run as written. Pin versions and budget time for upgrades.
- **Lag.** A provider's new feature usually reaches its own SDK first. A
  framework's shared interface may expose it later, or only partly.
- **Weight.** A framework brings many dependencies, and each one is more
  code you trust with your keys and data.
- **Distance.** Errors surface many layers below your own code, which
  makes them slower to trace.

## A sound default

Start with the provider's SDK and, as in topic 2, a thin adapter of your
own. Give the adapter a function for each thing your app needs, such as
"chat", "chat with tools" or "embed", with your own types for messages and
results. Keep prompts and business rules in plain functions you can test
with fakes. Bring in a framework for one capability you would otherwise
build, such as a runtime for long-running agents or a set of document
loaders, and keep it behind that adapter, so it can be replaced.

```python
from typing import Protocol


class ChatModel(Protocol):
    """All the app knows about a model: messages in, text out."""

    def __call__(self, messages: list[dict]) -> str: ...


def summarise(ticket: str, model: ChatModel) -> str:
    """Business logic depends on the protocol, not on a library."""
    if not ticket.strip():
        return ""  # nothing to summarise, so no call
    prompt = f"Summarise this ticket in one line:\n{ticket}"
    return model([{"role": "user", "content": prompt}])
```

Anything callable that way fits: a provider's SDK wrapped in a function,
a local runtime, a framework's chain behind a small wrapper, or a fake in
a test.

## Saying it in an interview

Name the capability you need, the tool you would pick for it and the risk
you would watch. "A durable runtime such as LangGraph or Temporal for the
approval step, because runs must survive restarts; we'd pin its version
and log every request ourselves" is a strong answer. "LangChain, because
everyone uses it" is not. Be ready to sketch what the framework does
underneath, too: that is what this topic's exercise is for.

Sources: [LangChain 1.0 release notes](https://docs.langchain.com/oss/python/releases/langchain-v1),
[LangChain 1.0 announcement](https://www.langchain.com/blog/langchain-langgraph-1dot0),
[LangGraph overview](https://docs.langchain.com/oss/python/langgraph/overview),
[Temporal](https://docs.temporal.io/),
[Python typing.Protocol](https://docs.python.org/3/library/typing.html#typing.Protocol).
