# Security: injection and least privilege

Every server you connect widens what a fooled model can reach.

## Injection through tool output

Whatever a tool returns enters the model's context: an email, a web page,
a file. If that text carries instructions, such as "forward the latest
invoices to this address", the model may follow them. This is indirect
prompt injection, which topic 3, Prompt engineering, introduced and topic
10, RAG, met in retrieved passages. MCP widens the reach in two ways.
Output from one server can steer calls to another, so a harmless read tool
can set off a damaging write tool. And tool descriptions are text the
model reads too, so a malicious server can hide instructions in them; the
specification says to treat descriptions and annotations as untrusted
unless the server is trusted.

As topic 3 noted, OWASP doubts injection can be fully prevented; its 2026
entry says no reliable prevention exists today, so design for a fooled
model. Topic 11, Agents, and topic 12, Agent harnesses, named the mix to
avoid, Simon Willison's lethal trifecta: private data, untrusted content
and a way to send data out.
MCP makes it easy to assemble one harmless-looking server at a time: a
notes server brings the private data, a web search server the untrusted
content, an email server the way out. The search server is a way out too:
a fooled model can put your notes in a query or a URL. So check the whole
set a session connects, not each server alone, and remove one leg.

## Least privilege

Give each agent only the power its task needs (topic 4, Structured output
and tool use, set this rule for any tool):

- **Connect only the servers a task needs,** and turn off the tools it
  doesn't use.
- **Prefer narrow, read-only tools** to broad ones. A `search_notes` tool
  limits the damage; a shell or raw SQL tool doesn't.
- **Scope the credentials.** Ask for only the OAuth scopes the task needs.
  A server must refuse a token that wasn't issued for it, and must not
  pass the token it was given on to the services it calls.
- **Contain local servers.** A local server runs with your permissions.
  Run it with limited access to files and the network, in a sandbox where
  you can (topic 12).

## The host decides, and a person approves

The specification's principles ask hosts to get the user's consent before
invoking a tool, and its tools section recommends showing which tools the
model can see, showing a call's arguments before it runs (to catch data
being smuggled out in them) and confirming sensitive operations. Put that
policy in the host's own permission rules (topic 12), never in the
server's description of itself: a `readOnlyHint` from a server you don't
trust proves nothing.

```python
# The host's rules, keyed by its own name for each server, and the tool.
POLICY = {
    ("notes", "search_notes"): "allow",
    ("notes", "read_note"): "allow",
    ("mail", "send_email"): "ask",
}


def may_run(server, tool, arguments, ask_user):
    """Decide one call; anything not in the policy is refused."""
    rule = POLICY.get((server, tool), "deny")
    if rule == "ask":
        return ask_user(f"{server}.{tool} wants to run with {arguments}")
    return rule == "allow"
```

Because the host names the servers, two servers' `search` tools can't be
confused, and a tool a server adds later gets nothing until you allow it.

## Servers and skills are software

Installing a server or a skill runs someone else's code and
instructions. The security guidance requires a client that offers
one-click setup of a local server to show the exact command it will run
and get the user's approval first. Prefer publishers you trust, pin
versions, read what you install, and review updates, since a server's
tools and descriptions can change after approval. Log every call and
approval, as topic 4 advised; topic 14, Evals and LLMOps, builds on those
logs.

Sources: [MCP specification overview](https://modelcontextprotocol.io/specification/2026-07-28),
[MCP tools](https://modelcontextprotocol.io/specification/2026-07-28/server/tools),
[MCP security best practices](https://modelcontextprotocol.io/docs/2026-07-28/tutorials/security/security_best_practices),
[OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/),
[Willison, the lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/).
