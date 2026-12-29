# What a harness is

Topic 11, Agents, built the core of an agent: a loop that calls the model,
runs the tools it asks for, appends the results and stops at a final
answer or a budget. An agent you can trust with a real codebase for an
hour needs much more around that loop, and the software around it is its
harness. The model decides what to do next; the harness decides what the
model sees, what it can touch, and what happens when it gets something
wrong. Put the same model in two harnesses and you get two different
agents.

## What a harness gives

- **The loop, run well.** Step and token budgets, retries on API errors
  (topic 2, Calling LLM APIs), progress shown as it happens, and a way for
  the user to stop the agent or correct it mid-task without starting over.
- **Context.** Each request is assembled from the system prompt,
  instructions the project keeps in a file, the tool definitions and the
  conversation so far, and kept under the model's window as the run grows
  (page 2). As of December 2026, many coding agents read `AGENTS.md`, an
  open format they share, so a team writes its conventions once.
- **Tools.** Built-in ones to read, search and edit files, run shell
  commands and fetch web pages, plus a way to add your own. Topic 13,
  Agent skills and MCP, covers the standard ways to add them.
- **Permissions.** Every tool call passes a check before it runs: allowed,
  denied, or put to a person (page 4). A sandbox limits what an allowed
  command can reach (page 5).
- **Hooks.** Your own code, run at fixed points such as before each tool
  call or when the agent says it is done, so that rules are enforced by a
  program rather than requested in the prompt (page 4).
- **Sessions.** The transcript is saved so a run can be resumed, forked or
  audited, and some harnesses snapshot the files they edit, so changes can
  be undone.
- **Delegation.** The agent can hand a job to a sub-agent with a fresh
  context (page 3).

Here is the topic 11 loop with those jobs slotted in, as methods of a
`harness` object you would write:

```python
def run(task, harness, call_model, max_steps=50):
    """The agent loop, with the harness's jobs around it."""
    messages = harness.start(task)  # system prompt, AGENTS.md, task
    harness.log(messages)  # the full transcript, for resuming
    for _ in range(max_steps):
        # keep the fitted list, so the next compaction is steps away
        messages = harness.fit(messages)  # under the token budget
        reply = call_model(messages, harness.tool_schemas)
        messages.append(reply["message"])
        harness.log([reply["message"]])
        if not reply["tool_calls"]:
            return reply["text"]
        for call in reply["tool_calls"]:
            # permissions, hooks and the sandbox all live in here
            result = harness.run_tool(call)
            messages.append(result)
            harness.log([result])
    raise RuntimeError(f"no answer after {max_steps} steps")
```

## Products and SDKs

Some harnesses are products, such as coding agents in a terminal or an
editor; others are SDKs, libraries that give you the parts to build your
own. Examples among many, as of December 2026:

- **Coding agents:** Anthropic's Claude Code; OpenAI's Codex CLI, open
  source under Apache 2.0; and OpenHands, an open-source coding agent that
  also ships an SDK.
- **Agent SDKs:** the Claude Agent SDK, which puts Claude Code's tools,
  agent loop and context handling in a Python or TypeScript library; the
  OpenAI Agents SDK; and Google's open-source Agent Development Kit (ADK).

These products change quickly. In June 2026 Google stopped serving its
open-source Gemini CLI to individual users of its consumer plans, and
pointed them to a new Antigravity CLI. So learn the parts, which every
harness has under some name, rather than one product's menus. In an
interview, a question about Claude Code or Codex is usually about those
parts: how it keeps a long task under the window, what it may run
without asking, and what stops it from damaging the machine it runs on.
This topic's project builds a small harness, the quickest way to good
answers.

Sources: [Claude Code: how it works](https://code.claude.com/docs/en/how-claude-code-works),
[Claude Agent SDK](https://code.claude.com/docs/en/agent-sdk/overview),
[Codex CLI](https://github.com/openai/codex),
[OpenHands](https://docs.openhands.dev/),
[OpenAI Agents SDK](https://openai.github.io/openai-agents-python/),
[Google ADK](https://adk.dev/),
[AGENTS.md](https://agents.md/),
[Gemini CLI to Antigravity CLI](https://developers.googleblog.com/an-important-update-transitioning-gemini-cli-to-antigravity-cli/).
