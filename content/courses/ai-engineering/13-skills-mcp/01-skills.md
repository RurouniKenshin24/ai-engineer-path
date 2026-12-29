# Skills: know-how loaded on demand

An agent that handles many kinds of work needs many procedures: how your
team writes release notes, which checks a supplier invoice needs, how to
fill in one particular PDF form. Put all of them in the system prompt and
every request pays for each one, while the irrelevant ones compete for
the model's attention. Topic 12, Agent
harnesses, showed what a growing context costs. A skill packages one
procedure so that the agent reads it only when a task calls for it.

## What a skill is

A skill is a folder. Its one required file, `SKILL.md`, opens with a short
YAML header, the frontmatter, holding at least a `name` and a
`description`, and continues with instructions in Markdown. Next to it can
sit scripts the agent may run, reference documents it may read, and
assets such as templates. Anthropic developed the layout and released it
as an open format, the Agent Skills specification. As of December 2026,
Anthropic's Claude products, OpenAI's ChatGPT and Codex, GitHub Copilot
and many other agents read it, each with its own install folders and
extras, such as an optional `agents/openai.yaml` for OpenAI's products.

## Progressive disclosure

A host loads a skill in stages:

1. **Metadata, at startup.** Each skill's name and description go into the
   model's instructions, about a hundred tokens per skill by the
   specification's estimate.
2. **Instructions, when chosen.** When a task fits a skill, the agent reads
   the whole `SKILL.md` into its context. The specification suggests
   keeping it under 5,000 tokens and moving detail into separate files.
3. **Files, as needed.** A reference file enters the context only when the
   agent opens it. A script can run without being read, so a step such as
   validating a form costs the tokens of its output, not of its code.

So fifty installed skills cost about 5,000 tokens until one is used, but
the choice rests on very little text. Write the description
to say what the skill does and when to use it, in the words users type.
Products differ here: Anthropic's docs say Claude matches a request
against the description, while Codex CLI, since version 0.176.0, lists
only names and locations by default, so OpenAI advises a name that says
what the skill does.

```python
def read_metadata(skill_md):
    """The name and description from a SKILL.md header, not its body."""
    meta = {}
    with open(skill_md, encoding="utf-8") as f:
        if f.readline().strip() != "---":
            raise ValueError(f"{skill_md}: no frontmatter")
        for line in f:
            if line.strip() == "---":  # end of header: stop reading
                missing = {"name", "description"} - meta.keys()
                if missing:
                    raise ValueError(f"{skill_md}: no {sorted(missing)}")
                return meta
            key, sep, value = line.partition(":")
            if sep and not line[0].isspace():
                meta[key.strip()] = value.strip()
    raise ValueError(f"{skill_md}: frontmatter never closed")
```

This reader handles only one-line `key: value` pairs. Frontmatter is YAML,
which can quote or fold a value, so a real loader uses a YAML parser. This
topic's exercise builds the next stage: a skill index that loads a body
only when a request matches.

## Skills, tools and MCP

A tool is an action the model can call (topic 4, Structured output and
tool use). An MCP server offers tools and data to any host that speaks
the protocol (pages 2 to 4). A skill is know-how: instructions, and
perhaps scripts, that tell the agent how to combine its tools for one
kind of task. They work together: a release-notes skill can rely on a Git
tool from an MCP server, and MCP's Skills extension, final as of December
2026 though host support is still arriving, lets a server publish skills
beside its tools.

## Trust

A skill is instructions and code that run with your agent's permissions.
Treat installing one like installing software: read every file, prefer
publishers you trust, and be wary of a skill that fetches instructions
from the web, since they can change after you reviewed it. Anthropic's
docs give the same advice; page 5 returns to it.

Sources: [Agent Skills specification](https://agentskills.io/specification),
[Anthropic Agent Skills](https://platform.claude.com/docs/en/agents-and-tools/agent-skills/overview),
[OpenAI skills](https://learn.chatgpt.com/docs/build-skills),
[GitHub Copilot agent skills](https://docs.github.com/en/copilot/concepts/customizations/agent-skills),
[MCP Skills extension](https://modelcontextprotocol.io/extensions/skills/overview).
