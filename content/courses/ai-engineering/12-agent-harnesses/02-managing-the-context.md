# Managing the context

An agent's context grows much faster than a chat's. Every file it reads,
every search and every test log is a tool result that stays in the
conversation and is processed again on every later step, whether the
harness resends the history or the provider keeps it (topic 2, Calling
LLM APIs). Topic 1, LLM fundamentals, showed the cost: more money and a
longer wait per step, and answers that tend to get worse as the context
fills with things that no longer matter, a decline Anthropic's compaction
docs cite as a reason to compact. In the end the run outgrows the window
and fails.

## The methods

From cheapest and least lossy to most:

- **Load less.** Tools that page, filter or truncate their results
  (topic 11, Agents) save more than any later clean-up.
- **Clear old tool results.** Replace an old result's content with a short
  stub and keep the call that asked for it. The model still sees what it
  did, and can run the tool again for the details. This needs no model
  call, and it often suffices: raw output is most of an agent's context,
  and its conclusions usually sit in the agent's own later messages.
- **Compact.** Have a model summarise the older part of the conversation
  and put the summary in its place, keeping the latest turns word for
  word. Whatever the summary leaves out is gone, so its prompt matters.
- **Truncate.** Drop the oldest turns, as topic 1's exercise did: simple,
  but blunt, because the oldest turn often states the task.
- **Move it elsewhere.** Notes and plans written to files outlive any
  summary (topic 11's memory), and a sub-agent can do noisy work in a
  context of its own (page 3).

Several of these are built in, as of December 2026. Anthropic's API has
context editing, which clears old tool results on the server, and
compaction on demand or at a token threshold, both in beta. OpenAI's
Responses API compacts once a conversation passes a `compact_threshold`
you set, or through a separate compact endpoint; the item that stands in
for the older turns is encrypted, not meant to be read. OpenHands' default
condenser keeps the first events and the latest ones and has a model
summarise the rest. Claude Code and Codex CLI compact automatically near
the limit, and on request with `/compact`.

## Rules for every method

- **Pin what must survive:** the system prompt, the task and the latest
  turns, word for word. Instructions given early in a chat can vanish in
  a summary, so put lasting rules in the instruction file the harness
  loads with every request.
- **Keep a tool call with its results.** Anthropic's API rejects a request
  whose call is not followed directly by its result, and OpenAI's guide
  says to return a result for every call. A cut between old and recent
  messages must leave each call and its results on the same side.
- **Mind the cache.** Changing an early message is a cache miss for all
  that follows (topic 1), so clear or compact in large batches once a
  threshold is passed, not a little on every step. As of December 2026,
  Anthropic's context editing has a `clear_at_least` setting for this.

A summary is only as good as its prompt, which might read:

```python
COMPACT_PROMPT = """\
Summarise the conversation above for the agent that will continue it.
Keep: the user's goal and constraints, decisions made and why, files
changed, commands that failed and their errors, and the next steps.
Leave out raw tool output that the agent can fetch again."""
```

This topic's exercise builds the clearing and compaction steps, cut rule
included.

Sources: [Anthropic context editing](https://platform.claude.com/docs/en/build-with-claude/context-editing),
[Anthropic compaction](https://platform.claude.com/docs/en/build-with-claude/compaction),
[Anthropic tool results](https://platform.claude.com/docs/en/agents-and-tools/tool-use/handle-tool-calls),
[OpenAI compaction](https://developers.openai.com/api/docs/guides/compaction),
[OpenAI function calling](https://developers.openai.com/api/docs/guides/function-calling),
[OpenHands condenser](https://docs.openhands.dev/sdk/guides/context-condenser),
[Claude Code](https://code.claude.com/docs/en/how-claude-code-works),
[Codex CLI commands](https://learn.chatgpt.com/docs/cli/slash-commands),
[Codex settings](https://learn.chatgpt.com/docs/config-file/config-reference).
