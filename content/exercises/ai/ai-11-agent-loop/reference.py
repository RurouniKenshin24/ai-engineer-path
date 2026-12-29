from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

# Given: the shapes your model adapter uses. The tests build and compare them, so keep them
# as they are.


@dataclass(frozen=True)
class ToolCall:
    """One tool call in a model's reply: its ID, the tool's name and the parsed arguments."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Reply:
    """What the model returns for one request.

    text is the reply's text, and the final answer when there are no tool calls. tool_calls
    holds the calls the model asks for, in order. tokens is what this call used, its input
    plus its output, as the API's usage reports them.
    """

    text: str
    tool_calls: tuple[ToolCall, ...] = ()
    tokens: int = 0


@dataclass(frozen=True)
class AgentResult:
    """How a run ended.

    answer is the final answer, or None if the run was stopped first. stopped is "answer",
    "max_steps" or "budget". steps is the number of model calls made, tokens the sum of
    their tokens, and messages the whole conversation, in order.
    """

    answer: str | None
    stopped: str
    steps: int
    tokens: int
    messages: list[dict]


def _run_tool(call: ToolCall, tools: dict[str, Callable[..., str]]) -> dict:
    """Run one call and return its result message; every failure becomes an error result."""
    tool = tools.get(call.name)
    if tool is None:
        content = f"unknown tool '{call.name}'; available tools: {', '.join(sorted(tools))}"
        is_error = True
    else:
        try:
            content, is_error = tool(**call.arguments), False
        except Exception as error:  # noqa: BLE001 - any failure goes back to the model
            content, is_error = f"{type(error).__name__}: {error}", True
    return {
        "role": "tool",
        "tool_call_id": call.id,
        "name": call.name,
        "content": content,
        "is_error": is_error,
    }


def run_agent(
    model: Callable[[list[dict]], Reply],
    tools: dict[str, Callable[..., str]],
    task: str,
    *,
    max_steps: int,
    max_tokens: int,
) -> AgentResult:
    """Run the agent loop on task until the model answers or a limit stops it.

    The conversation starts as [{"role": "user", "content": task}]. Each step:
    1. Before calling the model, stop with "max_steps" if max_steps calls have been made;
       otherwise stop with "budget" if the calls so far used max_tokens tokens or more.
    2. Call model(messages) with the conversation so far, and add reply.tokens to the total.
    3. Append {"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls},
       the reply's tuple as it is, even when it is empty.
    4. A reply with no tool calls is the final answer: return its text, even "", with
       stopped "answer", even if this call took the total past max_tokens.
    5. Otherwise run each call in order and append one result per call:
       {"role": "tool", "tool_call_id": call.id, "name": call.name, "content": str,
       "is_error": bool}.
       - A name that is not in tools: is_error True, and the content
         "unknown tool 'NAME'; available tools: " followed by the tools' names, sorted and
         joined by ", ".
       - Otherwise the content is tools[call.name](**call.arguments), a string, and is_error
         is False. If that raises an Exception, the content is "TypeName: message", as in
         "LookupError: no page 'Heron'", and is_error is True. Other BaseExceptions, such as
         KeyboardInterrupt, and errors raised by the model are not caught.
       One call's failure never stops the calls after it.
    The limits are checked only before a model call, so the last allowed step's calls still
    run and every call in messages has its result, and a run can end above max_tokens by up
    to one call. A stopped run has answer None. max_tokens is the budget for the whole run,
    not a per-reply output limit, which some APIs also call max_tokens. Raise ValueError if
    max_steps or max_tokens is less than 1, without calling the model.
    """
    if max_steps < 1 or max_tokens < 1:
        raise ValueError("max_steps and max_tokens must both be at least 1")
    messages: list[dict] = [{"role": "user", "content": task}]
    steps = used = 0
    while True:
        if steps == max_steps:
            return AgentResult(None, "max_steps", steps, used, messages)
        if used >= max_tokens:
            return AgentResult(None, "budget", steps, used, messages)
        reply = model(messages)
        steps += 1
        used += reply.tokens
        messages.append(
            {"role": "assistant", "content": reply.text, "tool_calls": reply.tool_calls}
        )
        if not reply.tool_calls:
            return AgentResult(reply.text, "answer", steps, used, messages)
        messages.extend(_run_tool(call, tools) for call in reply.tool_calls)
