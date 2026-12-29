# Grading outputs

A grader turns one output into a verdict. Use the cheapest one that
works: code where it can, a model where it must, and people to keep both
honest.

## Code graders

- **Exact match** suits labels, numbers and short facts. Normalise first,
  as Anthropic's examples do with whitespace and case, and nothing more:
  "$12.00" still fails against "$12", so parse values whose form varies.
- **Structure:** the reply parses, fits its schema (topic 4, Structured
  output and tool use) and cites only sources it was given (topic 10,
  RAG).
- **Properties:** includes or excludes a phrase, stays under a length,
  gives a number within a tolerance.
- **Execution:** run generated code or SQL against tests, in a sandbox.

Code graders are fast, free and repeatable, but brittle: a right answer in
an unexpected form fails. Overlap scores against a reference answer, such
as ROUGE or embedding similarity, reward resemblance, not correctness;
Husain and Shankar find them unhelpful as quality measures. For RAG,
score retrieval (recall@k, MRR) apart from faithfulness, as in topic 10.

## Rubrics

For free text, write a rubric: a short list of criteria, each pass or
fail, such as "states the 30-day window". Prefer several yes-or-no
criteria to one score from 1 to 10. Husain and Shankar note that raters,
people or models, disagree about what separates a 3 from a 4, and
OpenAI's guide recommends pass/fail or pairwise comparison for
reliability.

## LLM judges

A judge is a model shown the output, the rubric, and often the question
and a reference answer. Zheng et al. describe three set-ups: grading one
answer, comparing two, and grading against a reference. Ask for reasoning
before the verdict, which OpenAI's guide says improves results, check one
criterion per call, and end with a verdict in a fixed, parseable form.

Judges have known biases, measured mostly on 2023 models:

- **Position:** a judge comparing two answers favours one for where it
  stands. Zheng et al. found GPT-4's verdict survived swapping the answers
  in only 65% of cases. Wang et al. made ChatGPT, as the judge, rank
  Vicuna-13B above itself on 66 of 80 questions just by reordering.
- **Verbosity:** longer answers win without being better. When Zheng et
  al. padded answers with a reworded copy of their own lists, GPT-3.5 and
  Claude-v1 preferred the padded answer 91% of the time, GPT-4 9%. Tell
  the judge that length earns nothing.
- **Self-preference:** Zheng et al. saw signs that judges favour their own
  model's answers but couldn't confirm it. Panickssery et al. found that
  models rate their own outputs above others that humans rate as equal,
  and more so the better they recognise their own text. Grade with a
  different model, as Anthropic's testing guide advises, ideally of
  another family.

Newer models resist some of these, so measure your own judge. For
comparisons, Zheng et al. judge both orders and count only a
consistent win:

```python
def compare(judge, question, a, b):
    """Return "a", "b" or "tie", judging both orders.

    judge(question, first, second) returns "first" or "second".
    """
    one = judge(question, a, b)
    two = judge(question, b, a)
    if (one, two) == ("first", "second"):
        return "a"
    if (one, two) == ("second", "first"):
        return "b"
    return "tie"  # the verdict followed the order, not the answer
```

## Validate the judge

A judge is a classifier, so test it like one. Label a hundred or more
outputs yourself, run the judge on them, and measure the share of real
failures it catches and of good outputs it passes: its true positive and
true negative rates. Husain and Shankar suggest tuning its prompt on some
labels and keeping the rest for a final check; OpenAI's guide says to
scale a judge up only once it agrees with human labels. Check it again
whenever its model or prompt changes.

Sources: [Anthropic on building tests](https://platform.claude.com/docs/en/test-and-evaluate/develop-tests),
[Husain and Shankar's evals FAQ](https://hamel.dev/blog/posts/evals-faq/),
[OpenAI evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices),
[Zheng et al.](https://arxiv.org/abs/2306.05685),
[Wang et al.](https://arxiv.org/abs/2305.17926),
[Panickssery et al.](https://arxiv.org/abs/2404.13076).
