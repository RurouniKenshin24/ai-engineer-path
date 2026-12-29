# Tools for agents

Topic 4, Structured output and tool use, covered defining a tool well. An
agent leans on that harder: it calls tools many times in one run, with no
person checking each choice, and every result stays in the context for later
steps. The SWE-agent paper (Yang et al., 2024) calls the tools and their
output an agent-computer interface, and measured how much its design
matters.

## Shape tools around the task

- **Wrap tasks, not endpoints.** An agent that needs three calls to book a
  meeting, listing users, then their events, then creating one, has three
  chances to go wrong. OpenAI's function-calling guide says to combine
  functions that are always called in sequence; Anthropic's tools article
  suggests one `schedule_event` tool here. Don't overdo it: a tool with a
  dozen modes is as hard to choose as a dozen tools.
- **Make tools hard to confuse.** Count isn't the only problem; overlap is.
  OpenAI's agents guide reports setups that manage more than 15 distinct
  tools and others that struggle with fewer than 10 overlapping ones.
  Anthropic's article suggests a shared prefix per service, such as
  `crm_search` and `docs_search`.
- **Separate reading from writing.** Read-only tools can usually run without
  a check, even in parallel, though one that reaches the network can still
  carry data out (page 5). Tools that change things need more care. Make
  them idempotent where you can, so a repeated call does no harm twice
  (topic 2, Calling LLM APIs). OpenAI's agents guide suggests rating each
  tool's risk, by whether it writes, whether it can be undone and what it
  costs, and pausing before the risky ones (topic 12, Agent harnesses).

## Results that fit the context

A tool that returns 5,000 rows fills the context in one step, but too little
hurts as well. On SWE-bench Lite with GPT-4 Turbo, SWE-agent solved 18.0% of
the issues when its file viewer showed 100 lines at a time, against 14.3%
with 30 lines and 12.7% with the whole file. Its search returns at most 50
hits and otherwise asks for a narrower query; showing hits one at a time
scored 12.0%, as agents tended to step through every one.

Anthropic's article adds small defaults for paging and filtering, a note on
cut results saying how to get the rest, and names rather than opaque IDs,
keeping any ID the next call needs. Make empty results useful. In the ReAct
paper's error analysis on HotpotQA, searches that returned nothing useful
caused 23% of the failures. A result that suggests broader words gives the
model a next step.

Here `index.search` returns ranked hits:

```python
def search_docs(query: str, limit: int = 5, offset: int = 0) -> str:
    """Search the docs; return one page of hits the model can act on."""
    hits = index.search(query)
    if not hits:
        return f"No results for {query!r}. Try fewer or broader words."
    if offset >= len(hits):
        return f"Results end at {len(hits)}; call with a smaller offset."
    page = hits[offset : offset + limit]
    lines = [f"{hit.title} ({hit.url}): {hit.snippet}" for hit in page]
    shown = offset + len(page)
    if shown < len(hits):
        lines.append(f"Showing {offset + 1}-{shown} of {len(hits)}."
                     f" Call again with offset={shown} for more.")
    return "\n".join(lines)
```

## Watch the model use them

Judge a tool by transcripts, not by its definition: run real tasks, read
which tool the model chose, with which arguments, and what it did with the
result, and count wrong choices and repeated calls in your evals (topic 14,
Evals and LLMOps).

When a tool keeps being misused, change the tool before the prompt. If the
model sends dates in the wrong format, accept one format and say so in the
error; if it confuses two tools, merge or rename them. OpenAI's
function-calling guide says to use enums and object structure to prevent
invalid states; Anthropic's agents article calls such mistake-proofing
poka-yoke, a term from factories. SWE-agent's editor rejects an edit that
breaks the syntax and asks again; without that check, the solve rate fell
from 18.0% to 15.0%.

Sources: [Yang et al., SWE-agent](https://arxiv.org/abs/2405.15793),
[OpenAI, Function calling](https://developers.openai.com/api/docs/guides/function-calling),
[OpenAI agents guide](https://cdn.openai.com/business-guides-and-resources/a-practical-guide-to-building-agents.pdf),
[Anthropic, Writing effective tools for agents](https://www.anthropic.com/engineering/writing-tools-for-agents),
[Anthropic, Building effective agents](https://www.anthropic.com/engineering/building-effective-agents),
[Yao et al., ReAct](https://arxiv.org/abs/2210.03629).
