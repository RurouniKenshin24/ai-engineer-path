# Latency, caching and queues

## A latency budget

Start from the wait the user feels and share it out among the steps on
the request's path. For a chat, that is usually the time to the first
words, since streaming shows the rest as it arrives (topic 2, Calling LLM
APIs); for a job, the time to the result. A RAG chat that promises first
words within 2 seconds might plan, with made-up figures:

```python
budget_ms = {
    "sign-in check, load the conversation": 100,
    "rewrite the question (small model)": 400,
    "hybrid search": 150,
    "rerank": 200,
    "time to first token": 900,
    "network and slack": 250,
}
assert sum(budget_ms.values()) <= 2_000
```

When the sum is over, change the shape before tuning the steps:

- **Run independent steps side by side,** such as the search and an
  account lookup.
- **Make fewer model calls in a row.** A call whose output feeds the next
  step adds its whole time, not just its time to first token. Skip such
  steps, or give them to a smaller, faster model.
- **Send less input, or cache it.** Time to first token grows with the
  input and falls when a prefix is cached (topic 1, LLM fundamentals).
- **Cap the output** of steps whose whole reply is needed before the
  next can start, such as a tool call or a JSON field.

Plan for the 95th percentile, not the median. An agent that takes ten
steps can rarely meet a 2-second target with typical per-call latency:
show its progress, or run it as a job and say when it's done.

## Caching, layer by layer

- **The provider's prompt cache** reuses work on a repeated prefix,
  cutting cost and time to first token (topic 1). Design for it: put
  instructions, tool definitions and shared documents first, and
  whatever changes per user or request after them.
- **A response cache of your own,** in front of the model, returns a
  stored answer to an identical request, such as one document summarised
  for many people. A hit skips the call: no tokens, no wait. Expire
  entries when the source changes.
- **A semantic cache** in the same place also serves questions worded
  differently, matched by embedding (topic 8, Embeddings and semantic
  search). It hits more often and fails worse: a question about version 3
  of a product can get the steps stored for version 2. Keep it to answers
  that don't depend on who asks.
- **Intermediate results,** such as embeddings and slow tool results,
  saved between steps, with an expiry to match how fast they change.

Topic 14, Evals and LLMOps, covers what goes in a cache key, keeping
users' entries apart and watching hit rates.

## Rate limits and queues

Treat interactive and background work differently.

- **Interactive requests** need a fast answer or a fast "not now".
  Throttle on your side (topic 2), give each user or tenant a quota so
  that one can't spend the whole limit, and fail quickly with a clear
  message.
- **Background work** goes through a durable queue. The web request
  returns a job ID at once; workers take jobs at a pace that stays under
  the limit, retry with idempotency keys (topic 2), and set a job aside
  for a person after a few failed attempts. Waiting time then pays for a
  peak that would otherwise need higher limits.
- **Keep the two apart.** Give bulk work its own queue and a cap below
  the account's limit, such as a separate project or workspace with a
  lower limit, so that a nightly job can't starve the chat. Under
  overload, refuse or delay the least important requests first, as
  Google's SRE book describes, and watch the age of the oldest job in
  each queue.

Sources: [Google SRE book, Handling overload](https://sre.google/sre-book/handling-overload/).
