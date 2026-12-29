# Prompts, citations and refusals

## Assembling the prompt

A RAG prompt has three parts: instructions, the sources and the question.

- **Instructions.** Answer only from the sources, cite them, and give an
  exact sentence to reply with when they don't hold the answer.
- **Sources.** Number them, and give each its title and date, so that the
  model can cite them and weigh old against new. Retrieved text comes
  from whoever could edit the documents, and may carry instructions of
  its own: indirect prompt injection (Greshake et al., 2023). Wrap and
  escape it as topic 3, Prompt engineering, showed, and limit what a
  fooled model can do.
- **The question last.** For long inputs, Anthropic's and Google's guides
  both advise putting the documents first and the question at the end.

Order matters too. Models tend to use the start and end of a long context
better than the middle (topic 1, LLM fundamentals), so put the best
sources first and keep the list short. And the sources must fit what is
left of the context window once the instructions, the question and room
for the answer are set aside.

```python
REFUSAL = "I can't find that in the documentation."

SYSTEM = (
    "Answer using only the numbered sources. After each claim, cite "
    "the source it came from, such as [2]. If the sources don't "
    f"answer the question, reply exactly: {REFUSAL}"
)


def user_message(context, question):
    """The sources first, escaped so they can't close the tag."""
    safe = context.replace("&", "&amp;").replace("<", "&lt;")
    return f"<sources>\n{safe}\n</sources>\n\nQuestion: {question}"
```

## Citations

Citations let a user check an answer, and let your code check it too.
Asking the model to write `[n]` after each claim works with any model,
but nothing guarantees the numbers are right: a model can cite a source
you never sent, or one that doesn't say what it claims. Check in code
that every number points to a source you sent, then turn the numbers
into links. Whether each source really supports its claim needs an
evaluation (page 5).

Some APIs do the bookkeeping. As of December 2026:

- **Anthropic** accepts documents and search results with citations
  enabled, and returns the answer as text blocks, where a block that
  draws on a source lists the passages it cites. The API extracts the
  cited text itself, so every citation points to something you sent, but
  citations can't be combined with structured outputs.
- **Gemini's** grounding with Google Search returns grounding metadata
  whose supports link spans of the answer to the sources behind them,
  and its File Search reports the chunks it used in the same metadata.
- **OpenAI's** file search adds `file_citation` annotations, naming the
  file, to the reply.

## Refusing when unsupported

A model given sources that don't hold the answer often answers anyway.
Joren et al. (2024) found that strong models of the time, Gemini 1.5
Pro, GPT-4o and Claude 3.5, often gave a wrong answer instead of
abstaining when the context was insufficient. So don't rely on the
instruction alone:

1. **Gate on retrieval.** If even the best reranked score is below a
   threshold tuned on your evaluation set, skip the model and return the
   refusal. Log the question: it may show a gap in the documents.
2. **Give a way out.** Tell the model the exact sentence to use, as
   topic 3 advised, so that your code can recognise it.
3. **Check the answer.** A reply that is neither the refusal nor cited
   is unsupported: retry it, flag it or refuse.
4. **Measure both errors.** Count answers to questions the documents
   can't answer, and refusals of questions they can (page 5).

This topic's exercise builds the numbered context within a token budget,
and checks an answer's citations.

Sources: [Greshake et al.](https://arxiv.org/abs/2302.12173),
[Anthropic long-context tips](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices),
[Gemini long context](https://aistudio.google.com/docs/long-context?generate-content=true),
[Anthropic citations](https://platform.claude.com/docs/en/build-with-claude/citations),
[Anthropic search results](https://platform.claude.com/docs/en/build-with-claude/search-results),
[Gemini grounding with Google Search](https://aistudio.google.com/docs/google-search?generate-content=true),
[Gemini File Search](https://aistudio.google.com/docs/file-search?generate-content=true),
[OpenAI file search](https://developers.openai.com/api/docs/guides/tools-file-search),
[Joren et al.](https://arxiv.org/abs/2411.06037).
