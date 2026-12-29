# Tool errors and safety

## Errors are results

Tool calls fail in a few familiar ways: the model names a tool that
doesn't exist, sends arguments that don't parse or don't validate, or
calls a tool that then fails, because an order isn't found or a service
timed out. Don't let any of these crash the request. Turn each into the
result of its call, marked as an error, so that the model can fix its
arguments, try another way, or tell the user what went wrong.

Providers mark errors in different ways. As of December 2026, Anthropic's
`tool_result` has an `is_error` flag, Gemini suggests an `error` key in the
`response` object, OpenAI leaves the format of the output string to you,
and the Model Context Protocol has `isError` in tool results. Either way,
let the model see the error so it can correct itself.

Write errors for a reader that will act on them:

- **Say what was wrong and what would work:** "`limit` must be an integer
  from 1 to 50" beats "invalid input". For a rate limit, say when to try
  again.
- **Leave out internals.** No stack traces, paths or keys: whatever you
  return enters the context, where it can be echoed to the user.
- **Bound the retries.** A model may call the same failing tool again and
  again, so cap the attempts per tool and per turn.
- **Time out every tool,** and return the timeout as an error result.
- **Separate the model's mistakes from your outages.** A bad argument goes
  back to the model; a database that is down is your problem to retry
  with backoff (topic 2, Calling LLM APIs), or to report as a failed
  turn.

## Arguments are untrusted input

The model writes the arguments, and the model reads text that attackers
can control: web pages, emails, documents, other tools' results. A
prompt injection hidden in that text can steer the model into calls that
the user never asked for (topic 13, Agent skills and MCP, and topic 14,
Evals and LLMOps, go deeper). So treat every argument like input from the
internet. A schema checks only the shape: a valid string can still be
`../../etc/passwd` or `'; DROP TABLE orders; --`.

- **Check meaning inside the tool.** Resolve paths and refuse any outside
  the allowed folder, pass values to SQL as parameters, check IDs against
  what this user may see, and never hand model text to `eval` or a shell.
- **Give the least power that does the job.** Offer only the tools a task
  needs, prefer narrow tools to a raw SQL or shell tool, make them
  read-only where you can, and run them with the user's permissions.
  Enforce access in the system behind the tool, not in the prompt. OWASP
  lists these defences under Excessive Agency.
- **Ask a person before actions that matter.** Sending email, paying,
  deleting or changing someone's data should wait for the user's
  approval. Gemini's docs advise it for calls with significant
  consequences, and the MCP specification asks clients to confirm
  sensitive operations.
- **Keep secrets out of the context.** The tool's code adds credentials
  when it calls the real service; the model never sees them.

```python
from pathlib import Path


def safe_path(root, requested):
    """Resolve a model-chosen path; refuse anything outside root."""
    base = Path(root).resolve()
    path = (base / requested).resolve()  # follows .. and symlinks
    if not path.is_relative_to(base):
        raise PermissionError(f"{requested!r} is outside the folder")
    return path
```

The `PermissionError` becomes an ordinary error result. Log every call,
its arguments, its result and any approval, so you can audit what the
model did.

This topic's exercise builds the first half of this page: parse the
calls, validate them, run them, and return every failure as a result.

Sources: [Anthropic handle tool calls](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls),
[Gemini function calling](https://aistudio.google.com/docs/function-calling?generate-content=true),
[MCP tools specification](https://modelcontextprotocol.io/specification/2026-07-28/server/tools),
[OWASP Excessive Agency](https://genai.owasp.org/llmrisk/llm062025-excessive-agency/).
