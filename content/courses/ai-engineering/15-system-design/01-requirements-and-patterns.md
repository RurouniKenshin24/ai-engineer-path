# Requirements and patterns

Designing an LLM feature is ordinary system design with a few parts that
behave differently. Each request's cost depends on its tokens. Replies
take seconds, not milliseconds. The output can be wrong, and the same
request can get different answers. Unless you host the model, someone
else's rate limits cap your throughput. And text from users, documents
and tools can carry instructions. This topic puts the course together,
linking back to the topics that teach each piece.

## Ask before you draw

Group the questions so that none gets forgotten:

- **The job.** Who uses it, for what, with what going in and coming out.
  What a wrong answer costs: a clumsy how-to answer is an annoyance,
  another customer's document on screen is an incident. That cost
  decides how much checking, citing and human review the design needs.
- **The numbers.** Users, requests per user per day, and when they come:
  a tool used only in office hours runs at three times its daily average
  or more, since eight hours are a third of the day. Tokens per request,
  how much of each request repeats, and how long the replies are.
- **The limits.** A latency target, and which latency: the first words
  on screen for a chat, the finished result for a job. A budget. Rules
  for the data: what is personal or confidential, where it must stay,
  how long it may be kept and which providers may see it.
- **The quality bar.** How you will know the answers are good enough,
  before launch and after: an evaluation set, as topic 14, Evals and
  LLMOps, teaches.

Write each answer as a number with its assumption: "3,000 conversations a
day, mostly on weekday mornings", not "high traffic". When nobody can
give you a number, pick a reasonable one, say it out loud and move on.

## Pick the simplest pattern that works

Four patterns cover most LLM features, from the fewest moving parts to
the most:

- **One call.** A prompt and the input: classify this ticket, extract
  these fields, rewrite this paragraph. Topic 3, Prompt engineering, and
  topic 4, Structured output and tool use, cover it.
- **A workflow.** Model calls and code steps in an order fixed in
  advance: route a question, then answer it; draft, then check the
  draft. Cost and latency are predictable, and each step can be tested
  on its own.
- **RAG.** Retrieve passages from your own data and answer from them with
  citations (topic 10, RAG), for knowledge that is private, changes or
  must be cited. It adds an index to keep fresh and permissions to
  enforce.
- **An agent.** The model picks the next tool call, in a loop, until the
  task is done: for tasks whose steps can't be known in advance. The
  number of calls, and so the cost and latency, varies per request, so
  an agent needs budgets, stopping rules and, for actions that change
  things, a person's approval. Topic 11, Agents, compares agents with
  workflows; topic 12, Agent harnesses, covers approvals; topic 13,
  Agent skills and MCP, how agents reach tools.

Real systems combine them: a routing workflow might send most questions
to RAG and a few to an agent.

Choose the pattern first, because it sets what follows: how many model
calls one user action makes, whether they run one after another or side
by side, and what can go wrong. An agent that takes ten steps makes ten
model calls, each with a longer context than the last. Say why simpler
patterns won't do before reaching for a more complex one.
