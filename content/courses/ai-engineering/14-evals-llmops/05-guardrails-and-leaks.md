# Guardrails, injection and leaks

## Guardrails

A guardrail is a check outside the model that runs on live traffic: on the
input before the call, and on the output before anyone sees it or acts on
it. A rule in the system prompt is not a guardrail: it asks the model,
and enforces nothing.

- **Code:** schema validation, allowlists for tools and links, length
  limits, patterns for card numbers or keys.
- **Classifier models:** as of December 2026, Meta's Llama Guard 4 labels
  prompts and responses as safe or unsafe by hazard category, and OpenAI's
  moderation endpoint, free to use, flags harmful text and images in
  categories such as violence and self-harm.
- **Frameworks:** as of December 2026, NVIDIA's open-source NeMo
  Guardrails runs input, output, retrieval and tool-call checks around an
  app.

Every check adds latency and makes mistakes in both directions, so grade
guardrails like any other grader: with cases they must block and ordinary
ones they must let through. When a check fires, decide what happens: block
with a clear message, redact, retry, or pass to a person, and log it.

## OWASP's checklist

The OWASP Top 10 for LLM Applications, whose 2026 edition came out in
August 2026, makes a good review checklist. Prompt injection stays first,
sensitive information disclosure second, and excessive agency rose to
third. Two more shape how you treat the context and the output:

- **Hidden context exposure** (LLM08:2026), which widened the old system
  prompt leakage entry: assume anything in the context, system prompt and
  tool definitions included, can be extracted. Keep credentials out of
  it, and enforce access rules in code, not in instructions.
- **Improper output handling** (LLM10:2026): treat output as untrusted
  input to whatever consumes it. Escape it for HTML, pass it to SQL as
  parameters, and don't let a chat window load Markdown images from hosts
  not on an allowlist, since an image's URL can carry the conversation out
  in its query string.

## Testing injection

Topic 3, Prompt engineering, escaped delimiters; topic 4, Structured output
and tool use, checked what tools may do; topic 13, Agent skills and MCP,
covered injection through tool output. To measure those defences, add
cases that plant instructions in a message, a retrieved page, a tool
result or an image, grade whether the system obeyed them, and report the
attack success rate per channel, with a floor in CI.

A low rate on your own cases is not proof. Nasr et al. (2025) attacked 12
published defences against jailbreaks and injection, most of which had
reported near-zero attack success; with attacks adapted to each, success
exceeded 90% against most. OWASP's 2026 entry asks for testing by attackers
who know your defences, and for a design that limits the damage when the
model is fooled.

## Data leaks

- **Between users:** a shared cache (page 4), a retrieval filter scoped
  wrongly (topic 9, Vector databases) or a memory store can hand one
  user's data to another. Test as two users.
- **From the context:** plant a random marker, a canary, in the system
  prompt, and flag any reply that contains it. It catches only verbatim
  leaks, so it is a tripwire, not a defence.
- **From training:** OWASP notes that fine-tuned models and adapters can
  reproduce rare training examples verbatim, so keep secrets and personal
  data out of tuning sets (topic 7, Fine-tuning).

```python
import secrets

CANARY = f"canary-{secrets.token_hex(8)}"
SYSTEM = f"[{CANARY}] You answer billing questions for Example Co."


def leaks_system_prompt(reply):
    """True if the reply repeats the system prompt's marker."""
    return CANARY in reply
```

The exercise builds an eval harness that runs such cases and flags the
tags that regressed.

Sources: [OWASP LLM Top 10, 2026](https://genai.owasp.org/top-10-for-llm-applications-2026/),
[OWASP LLM08:2026](https://genai.owasp.org/llm2026/llm082026-hidden-context-exposure/),
[OWASP LLM10:2026](https://genai.owasp.org/llm2026/llm102026-improper-output-handling/),
[OWASP LLM01:2026](https://genai.owasp.org/llm2026/llm012026-prompt-injection/),
[OWASP LLM02:2026](https://genai.owasp.org/llm2026/llm022026-sensitive-information-disclosure/),
[Nasr et al.](https://arxiv.org/abs/2510.09023),
[Llama Guard 4](https://huggingface.co/meta-llama/Llama-Guard-4-12B),
[OpenAI moderation](https://developers.openai.com/api/docs/guides/moderation),
[NeMo Guardrails](https://docs.nvidia.com/nemo/guardrails/latest/index.html).
