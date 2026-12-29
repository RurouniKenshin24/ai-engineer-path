# Instructions and system prompts

The model knows only what is in its context: your instructions, any examples
and documents, and the conversation so far. It has never seen your product,
your users or last week's decisions, so wherever the prompt leaves a gap, it
fills the gap with the most typical answer. Most prompt engineering is the
work of closing those gaps. Treat every technique in this topic as something
that tends to help and that you confirm on your own cases, not as a rule
that always works: the last page shows how to check.

## Say what you want

Write for a capable newcomer who has the prompt and nothing else. Covering
these usually helps:

- **The task and why it matters.** "Summarise this ticket" leaves more to
  guess than "Summarise this ticket for the on-call engineer, who has a
  minute to decide whether to wake someone up". With the reason, the model
  can make sensible choices you didn't spell out; Anthropic's guide notes
  that its models generalise from an explanation.
- **What a good result looks like.** Audience, length, tone, what to
  include and what to leave out. Models trained to follow instructions
  closely tend to do what was asked and little more, so if you want more,
  ask for it.
- **The awkward cases.** Empty input, a question outside your scope,
  missing information. Without a rule, the model improvises.
- **Steps, when order matters.** A numbered list makes the order and the
  full set of steps clear.

Two habits of style help too. Say what to do rather than only what to
avoid: "answer in two sentences" steers better than "don't ramble". And
state rules calmly. Emphasis such as "CRITICAL: you MUST", which older
models sometimes needed, can make newer ones apply a rule too eagerly:
Anthropic's guide says to soften it, and Google's advises against overly
persuasive language.

With long documents, Anthropic's and Google's guides both suggest putting
the material first and your question at the end; Anthropic reports answers
up to 30% better in its tests with complex, multi-document inputs. OpenAI's
GPT-4.1 guide found instructions at both the start and the end of a long
context worked best for that model. Placement is worth measuring, not
assuming.

## System prompts

Chat APIs take standing instructions apart from the conversation, as a
system prompt or developer instructions; the first page of topic 2, Calling
LLM APIs, shows where each provider puts them. Providers train their models
to give these instructions more weight than the user's, though not without
limit: OpenAI's Model Spec ranks developer instructions above user ones, and
Anthropic's constitution for Claude gives operators, who usually write the
system prompt, more trust than users, while saying this is not a strict
hierarchy. Put there what holds on every request:

```python
SYSTEM = """You answer billing questions for the clients of a small
accounting firm. Use plain language and keep answers under 120 words.
If a question is about tax advice, say that an accountant will reply
within one working day, and do not answer it yourself."""
```

A role ("You answer billing questions for…") sets tone, vocabulary and
focus. Don't expect a persona alone to make the model know more: a study of
162 personas across four model families found no gain on factual questions
on average (Zheng et al.).

A system prompt is not a security boundary either. Users can sometimes talk
a model out of its rules or get it to repeat them, and Google's docs warn
that system instructions don't fully prevent jailbreaks or leaks. Keep
secrets out of prompts, and enforce in code whatever must always hold. A
system prompt that rarely changes also makes a good cacheable prefix
(topic 1, LLM fundamentals).

Sources: [Anthropic's prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices),
[Google's prompting guide](https://aistudio.google.com/docs/prompting-strategies),
[OpenAI's GPT-4.1 guide](https://developers.openai.com/cookbook/examples/gpt4-1_prompting_guide),
[OpenAI Model Spec](https://model-spec.openai.com/),
[Claude's constitution](https://www.anthropic.com/constitution),
[Zheng et al.](https://arxiv.org/abs/2311.10054),
[Google on system instructions](https://docs.cloud.google.com/gemini/platform/models/prompts/system-instructions).
