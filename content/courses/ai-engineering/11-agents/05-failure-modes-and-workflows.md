# Failure modes, and when a workflow is better

## How agents fail

- **Loops.** The model repeats a step that didn't help, a frequent error in
  the ReAct paper. A step cap stops the bill; noticing the same call with
  the same arguments, and saying so in the result, often breaks the loop
  sooner.
- **Errors that compound.** Later steps build on earlier ones. If every step
  succeeded 95% of the time, independently, a 10-step run would succeed only
  about 60% of the time, and a 20-step run about 36%. Real steps aren't
  independent and models can recover, but the arithmetic shows why fewer,
  better tools help.
- **Claiming success.** A model may report a task done when it isn't:
  tests never run, a record never saved. Check outcomes in code where you
  can.
- **Drift.** In a long run, the goal gets buried under tool results and
  the agent wanders. Short results (page 3) and a kept plan (page 4) help.
- **Following text it shouldn't.** Tool results are written by others,
  and a web page or an email can carry instructions (topic 4, Structured
  output and tool use). Simon Willison calls one combination the lethal
  trifecta: an agent that can read private data, sees untrusted content
  and can send data out can be steered into leaking it. Topic 12, Agent
  harnesses, and topic 13, Agent skills and MCP, cover the defences.
- **Runaway cost and latency.** Every step is another model call with a
  longer context.

A trace, a record of every model and tool call in a run, shows where each of
these happened; evals that score whole runs measure how often (topic 14,
Evals and LLMOps).

## When a workflow is better

If a fixed workflow handles every request, write it in code; Hugging Face's
smolagents docs say agents are often overkill. A workflow is cheaper, faster
and easier to test, and it fails in ways you can predict. Anthropic's guide
names five common workflow patterns, which LangGraph's docs also teach:

- **Prompt chaining:** each call works on the last one's output, with
  checks between them.
- **Routing:** a first call labels the input, and code sends it to the
  right handler.
- **Parallelization:** independent parts run at once, or the same task runs
  several times and the answers are voted on.
- **Orchestrator-workers:** a model splits the task into subtasks that it
  decides at run time, workers handle them, and the results are combined.
- **Evaluator-optimizer:** one call drafts, another grades the draft
  against criteria, and the loop repeats until it passes or a cap is hit.

```python
def triage(ticket, classify, handlers, fallback):
    """A routing workflow: the model only labels; code decides the path."""
    label = classify(ticket)  # one constrained call, such as an enum
    handler = handlers.get(label, fallback)  # unknown label: a person
    return handler(ticket)
```

OpenAI's guide sorts agent designs by how many agents run: one, looping with
its tools, or several, either called as tools by a manager agent, much like
orchestrator-workers, or handing the run to one another as peers.

Reach for an agent when the path can't be known in advance, because each
step depends on what the last one found, as in tracking down a bug or an
open research question. Even then, start small: Anthropic advises the
simplest solution that works, which for many applications is one
well-prompted call with retrieval, and OpenAI's guide says to get the
most from one agent before adding more.

In an interview, name the steps you would fix in code, the decision you
would leave to the model, the limit that stops it, and how you would know
it works.

Sources: [Anthropic, Building effective agents](https://www.anthropic.com/engineering/building-effective-agents),
[OpenAI agents guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf),
[Hugging Face, smolagents intro](https://huggingface.co/docs/smolagents/conceptual_guides/intro_agents),
[LangGraph, Workflows and agents](https://docs.langchain.com/oss/python/langgraph/workflows-agents),
[Simon Willison, The lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/),
[Yao et al., ReAct](https://arxiv.org/abs/2210.03629).
