# Sub-agents

A sub-agent is a second agent that the main agent starts to do one
self-contained job. It gets a fresh context holding only its own system
prompt and a brief written by the main agent, often a narrower set of
tools, and it runs its own loop until it can report back. The main agent
sees one tool call going out and one result coming back: the report,
never the forty files the sub-agent read on the way.

## What it buys

- **A clean main context.** Searching a large codebase or reading long
  logs produces output the main agent will never need again. In a
  sub-agent, it never enters the main conversation: page 2's goal,
  reached without any clean-up.
- **Focus.** A fresh context holds only the brief, with none of the main
  conversation's dead ends. A reviewer that did not write the code reads
  it without the author's assumptions.
- **Narrower powers.** An explorer that can only read and search can't
  change anything, whatever instructions it meets in the files it reads.
- **Parallel work.** Independent jobs, such as comparing three
  libraries, run at once.
- **A cheaper model** for jobs that don't need the main one.

## What it costs

- **Tokens.** Every sub-agent builds its own context from scratch.
  Anthropic reported in June 2025 that its multi-agent research system
  used about 15 times as many tokens as a chat, against about 4 times for
  a single agent; as of December 2026, OpenAI's Codex docs warn of the
  same effect.
- **Detail lost at both hand-offs.** The sub-agent knows only what the
  brief says, and the main agent learns only what the report says. Write
  the brief as you would for a new colleague: the goal, what is already
  known or excluded, the limits, and the form of the answer. Ask for
  evidence, such as file paths and line numbers, that the main agent can
  check.
- **Conflicts.** Two sub-agents editing the same files at once undo each
  other's work. Run parallel jobs read-only, or give each its own copy of
  the code, such as a separate Git worktree.
- **Harder debugging.** A wrong answer may start in a sub-agent's
  transcript, so keep them all.

Anthropic's report adds that work needing a shared context, or with many
dependencies between its parts, suits several agents poorly, and that
most coding tasks offer less parallel work than research does.

## Two ways to wire it

Topic 11, Agents, described the two ways to wire several agents. In the
**agent-as-tool** pattern, the main agent calls the sub-agent like any
tool, waits for its result and stays in charge; in a **handoff**, the
other agent takes over the conversation. Coding agents use the first for
their sub-agents. As of December 2026, the OpenAI Agents SDK offers both,
as `Agent.as_tool()` and handoffs. Claude Code defines sub-agents in
Markdown files whose front matter can set their tools and model, and
returns only each one's summary to the main conversation. Codex CLI
defines them in TOML files, starts one only when a request or a project
instruction calls for it, and has them inherit the main session's
sandbox.

As a tool, a sub-agent is a function that runs the loop from topic 11,
here `agent_loop`, on a new message list and returns its answer:

```python
EXPLORER = (
    "You explore a codebase for another agent. Read and search only. "
    "Reply with what you found: file paths, line numbers and short "
    "quotes, and say what you could not find."
)


def explore(brief, read_tools, call_model, agent_loop, max_steps=20):
    """Run a read-only sub-agent in a fresh context; return its report."""
    messages = [
        {"role": "system", "content": EXPLORER},
        {"role": "user", "content": brief},
    ]
    return agent_loop(messages, read_tools, call_model, max_steps)
```

The main agent gets `explore` as one more tool, described by when to use
it: "to find where something is defined or used when you don't know which
files to read".

Sources: [Anthropic multi-agent research system](https://www.anthropic.com/engineering/multi-agent-research-system),
[OpenAI Agents SDK: multiple agents](https://openai.github.io/openai-agents-python/multi_agent/),
[Claude Code subagents](https://code.claude.com/docs/en/sub-agents),
[Codex subagents](https://learn.chatgpt.com/docs/agent-configuration/subagents).
