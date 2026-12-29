# Why evals

A unit test checks behaviour you wrote down in code. An LLM feature's
behaviour comes from a prompt, a model and the input together, and you can't
read it off any of them: a reworded prompt, a model upgrade or a new kind of
question can change answers you never looked at. An eval measures that
behaviour on cases you chose, graded the same way every time, so that each
change becomes a measured decision, not a hunch.

## The parts of an eval

- **A dataset:** inputs, each with what a good answer must do, and tags
  for its slice, such as the feature or the kind of case.
- **The system under test:** the whole app, with its retrieval, tools and
  post-processing, not just the prompt.
- **Graders:** code, a model or a person decides whether each output
  passes (page 2).
- **A report:** pass rates overall and per tag, compared with the last
  accepted run (page 3).

## Start by reading outputs

Husain and Shankar call error analysis the most important activity in evals:
before writing a grader, read at least a hundred real traces (page 4), note
in a sentence what went wrong in each, then group the notes into failure
modes and count them. The counts tell you what to measure. A generic score
such as "helpfulness" measures something, but rarely the failure your users
hit.

Your idea of a good answer changes as you read. Shankar et al. found
that people refine their criteria while grading, which they call criteria
drift, so settle what passes after reading real outputs, not before.

## A dataset that lasts

Topic 3, Prompt engineering, set out the basics: real inputs, a check for
each, awkward and hostile cases, and a held-out part. To keep such a fixed,
checked set, often called a golden dataset, useful:

- **Draw cases from production,** such as logs, support tickets and
  replies users marked as bad, with personal data removed. Keep their
  mess: OpenAI's guide advises keeping a typo that changed the answer.
- **Cover the slices that matter,** including cases whose right answer is
  a refusal, and tag each case, so a drop in one slice can't hide in the
  average.
- **Write down the behaviour you expect,** not one reference reply, wherever
  many wordings are right.
- **Version the dataset with the code,** and add a case for every failure
  found in production.
- **Read synthetic cases before they go in.** A model can fill thin slices
  quickly, but its idea of a hard question is not your users'.

## Two kinds of eval

Anthropic's guide to agent evals separates capability evals, which
target tasks the system still struggles with and start with a low pass
rate, from regression evals, which ask whether it still does what it used
to and should pass nearly every case. A capability case that passes
reliably graduates into the regression suite. For agents, the guide adds,
grading the outcome, such as whether the booking exists, often beats
grading the exact path, since agents find valid routes you didn't plan.
Record each run's steps, its tool errors and whether it stopped at its
step limit, which is not a success (topic 11, Agents).

Public benchmarks help you shortlist models, but only your own cases show
whether a model does your job. Offline evals run a fixed dataset before you
ship; online evals grade a sample of live traffic afterwards (page 4). You
need both.

Sources: [Husain and Shankar's evals FAQ](https://hamel.dev/blog/posts/evals-faq/),
[Shankar et al.](https://arxiv.org/abs/2404.12272),
[OpenAI evaluation best practices](https://developers.openai.com/api/docs/guides/evaluation-best-practices),
[Anthropic on agent evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents).
