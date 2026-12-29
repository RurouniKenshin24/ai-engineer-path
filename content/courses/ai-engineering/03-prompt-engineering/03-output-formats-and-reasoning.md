# Output formats and reasoning

## Asking for a format

Say exactly what format the reader, a person or your code, needs:

- **Name the shape.** "Three bullet points of at most 15 words", "one word:
  positive, negative or neutral". Default length and style vary by model
  and version, so don't rely on them.
- **Show it.** One example of the exact output often settles what a
  paragraph of description leaves open.
- **Leave a way out.** When the answer may not be in the input, tell the
  model what to reply in that case, such as "not stated". Anthropic's docs
  note that permission to admit uncertainty can sharply cut invented
  answers, and Google's sample grounding prompt has a "not available" reply.
- **Make the answer easy to find.** If the model may explain itself, ask
  for the final answer inside a tag such as `<answer>`, and extract it.

When code reads the output, prefer a structured output feature, which holds
the reply to a JSON schema you supply (topic 4, Structured output and tool
use), and still validate what comes back. Older tricks fade: writing the
first characters of the model's reply for it (prefilling the reply) was a
common way to force JSON, but as of December 2026 Anthropic's API rejects
this on every model after the Claude 4.5 generation.

## Reasoning

Chain-of-thought (CoT) prompting asks the model to work through intermediate
steps before it answers. Worked-step examples improved arithmetic,
commonsense and symbolic reasoning in large models (Wei et al.), and so, on
similar tasks, did simply adding "Let's think step by step" (Kojima et al.).
A common explanation: the model writes one token at a time, so written steps
become context for the answer and give it more computation before it
commits.

Two things follow. To help, the reasoning has to come before the answer:
an explanation written after it can only justify what is already there. And
reasoning costs output tokens and time.

Many current models are reasoning models, trained to think before they
answer. As of December 2026, the big providers' APIs show that thinking only
as a summary, if at all, while some, such as DeepSeek's, return it in full.
Advice on prompting these models broadly agrees:

- **OpenAI:** asking a reasoning model to "think step by step" is
  unnecessary and can sometimes hurt; give it the goal and the constraints.
- **Anthropic:** a general instruction such as "think thoroughly" often
  beats a hand-written plan of steps.
- **Google:** its thinking models generally needn't write out their steps in
  the reply, and "think very hard" can help on hard problems, though its own
  sample template still asks for step-by-step thinking.

Control the depth mainly with the API's setting: effort in Anthropic's and
OpenAI's APIs, the thinking level in Gemini's (as of December 2026). An
independent study found that explicit CoT prompts gave non-reasoning models
small average gains and more variable answers, and reasoning models little
or nothing, while costing far more time and tokens (Meincke et al.).

```python
COT_FALLBACK = """Work through the problem step by step first.
Then give only the final number inside <answer></answer> tags."""
```

With thinking off, this is still worth testing on multi-step problems. Two
related tools trade cost for accuracy: self-consistency, which samples
several reasoning paths and keeps the most common answer (Wang et al.), and
a chain of separate calls, such as draft, review and revise, which lets you
check each step.

Don't read written reasoning as a faithful record of how the model reached
its answer. Studies have found explanations that omit what actually swayed
the answer, in older models (Turpin et al.) and in reasoning models (Chen et
al.).

Sources: [Anthropic on hallucinations](https://platform.claude.com/docs/en/test-and-evaluate/strengthen-guardrails/reduce-hallucinations),
[Anthropic on prefilling](https://platform.claude.com/docs/en/build-with-claude/working-with-messages),
[Wei et al.](https://arxiv.org/abs/2201.11903),
[Kojima et al.](https://arxiv.org/abs/2205.11916),
[DeepSeek thinking mode](https://api-docs.deepseek.com/guides/thinking_mode),
[OpenAI on reasoning models](https://developers.openai.com/api/docs/guides/reasoning-best-practices),
[Anthropic's prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices),
[Google's prompting guide](https://aistudio.google.com/docs/prompting-strategies),
[Meincke et al.](https://arxiv.org/abs/2506.07142),
[Wang et al.](https://arxiv.org/abs/2203.11171),
[Turpin et al.](https://arxiv.org/abs/2305.04388),
[Chen et al.](https://arxiv.org/abs/2505.05410).
