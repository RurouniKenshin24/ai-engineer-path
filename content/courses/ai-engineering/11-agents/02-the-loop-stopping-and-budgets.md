# The loop, stopping and budgets

An agent loop has four parts. The **state** is the conversation so far:
the task, each of the model's turns and each tool result. The model reads
it and **decides**: call these tools, or answer. Your code **acts** by
running the calls, and their results are the **observation**, appended to
the state for the next decision. Topic 4, Structured output and tool use,
built one round of this. An agent repeats it until something says stop,
and that something has to be designed.

## Ways a run ends

- **The model answers.** A reply with no tool calls is the final answer.
  Some designs give the model a finish tool instead, as ReAct's
  `finish[answer]` was, so that stopping is a deliberate call with
  structured arguments rather than an absence.
- **A step limit.** A cap on model calls catches a model going round in
  circles.
- **A budget.** A cap on tokens, money or wall-clock time.
- **A blocker.** A failure the model can't get past, or an action that
  needs a person, hands the run back to the user. OpenAI's guide names
  both triggers: too many failed attempts, and high-risk actions.

Return the reason with the result. A run cut off at its step limit is not
a success, and the caller, the logs and your evals (topic 14, Evals and
LLMOps) all need to tell the two apart, just as code checks a reply's
stop reason (topic 2, Calling LLM APIs).

Agent frameworks build limits in, with different defaults. As of December
2026, OpenAI's Agents SDK caps turns at `max_turns`, 10 by default, and
raises `MaxTurnsExceeded` unless you register a handler for it. Claude's
Agent SDK has `max_turns` and `max_budget_usd`, with no limit unless you set
one. LangGraph raises `GraphRecursionError` when a run passes its recursion
limit, a count of graph steps. Hugging Face's smolagents stops at
`max_steps`, 20 by default.

## Keeping count

```python
from dataclasses import dataclass


@dataclass
class Limits:
    """One run's limits; ask stop_reason() before each model call."""

    max_steps: int
    max_tokens: int
    steps: int = 0
    tokens: int = 0

    def record(self, tokens: int) -> None:
        """Count one model call and the tokens its usage reported."""
        self.steps += 1
        self.tokens += tokens

    def stop_reason(self) -> str | None:
        if self.steps >= self.max_steps:
            return "max_steps"
        if self.tokens >= self.max_tokens:
            return "budget"
        return None  # room for another call
```

The exercise puts these checks into a full loop.

## Setting the limits

**A budget is passed by up to one call.** You learn what a call cost only
when it returns, so a budget checked between calls can end above its limit.
Each call usually costs more than the one before, because it resends the
whole conversation (caching makes the repeated part cheaper, not free; topic
1, LLM fundamentals). To bound the overshoot, cap each call's output with
the API's output limit, and stop when what is left can't cover one more
request. Claude's Agent SDK docs, for one, warn
that a run can pass its `max_budget_usd` and suggest leaving headroom.

**Set the step cap from data.** Run your evaluation tasks, see how many
steps the successful runs took, and set the cap a little above that. The
ReAct authors did the same: their combined method gave up on ReAct after
7 steps on HotpotQA, because more steps didn't help, and fewer than 1 in
100 correct answers took that many.

**Don't throw the work away.** When a limit stops a run, return what it
found, say plainly that it is incomplete, and keep the transcript. If the
tools of the last step still ran, every call has its result, so a person can
read the transcript or the run can resume with a bigger budget. As of
December 2026, some frameworks, smolagents among them, make one last call
without tools, asking the model for its best answer from the transcript.

Sources: [OpenAI agents guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf),
[OpenAI Agents SDK, Running agents](https://openai.github.io/openai-agents-python/running_agents/),
[Claude Agent SDK reference](https://code.claude.com/docs/en/agent-sdk/python),
[LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api),
[smolagents agents reference](https://huggingface.co/docs/smolagents/reference/agents),
[Yao et al., ReAct](https://arxiv.org/abs/2210.03629).
