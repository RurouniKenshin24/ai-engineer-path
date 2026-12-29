# Testing in CI

Two kinds of test guard an LLM feature. Unit tests with fakes ask
whether your code does what you meant; evals ask whether the system's
answers are good enough. Run the first on every commit, and the second
whenever something that shapes the answers changes: a prompt, the model,
its settings, retrieval or the dataset.

## Unit tests with fakes

Topic 2, Calling LLM APIs, put the model call behind one function so that
a test can pass in a fake that returns scripted replies. Most of an LLM
app's code can be tested that way, fast, free and repeatably:

- **Prompt assembly:** the right template version, every value filled,
  untrusted text escaped (topic 3, Prompt engineering).
- **Parsing:** the replies you expect and the ones you don't, such as
  invalid JSON, a reply cut off at the token limit, a refusal or a call to
  a tool that doesn't exist (topic 4, Structured output and tool use).
- **Control flow:** retries, fallbacks, step limits and guardrails, each
  driven down its failure path on purpose.

```python
import pytest


def test_a_cut_off_reply_is_never_used():
    # FakeTransport is topic 2's: it returns these scripted responses.
    # classify and IncompleteReply stand for your app's own code;
    # "max_tokens" is Anthropic's name for a reply cut off at the limit.
    fake = FakeTransport({"text": '{"label": "bil',
                          "stop_reason": "max_tokens"})
    with pytest.raises(IncompleteReply):
        classify("My invoice is wrong", transport=fake)
    assert "My invoice is wrong" in fake.requests[0]["prompt"]
```

A fake can't tell you whether an answer is any good; an eval can.

## Evals as a gate

- **Pin what you can:** the model snapshot, its settings, and the prompt
  and dataset versions, so that a change in the score has one cause.
- **Compare with a baseline,** the last accepted run, per tag and case by
  case. Fail the build when a tag drops by more than a tolerance, and set
  the tolerance from how much reruns of an unchanged version vary; topic
  3 showed how wide that margin is on small sets.
- **Set floors for what must never fail,** such as leaking data or
  obeying a planted instruction (page 5), at 100% whatever the baseline.
- **Repeat cases that flip.** Anthropic's agent-eval guide separates
  pass@k, the chance that at least one of k tries succeeds, from pass^k,
  the chance that all k do. At 75% per try, all three of three tries pass
  only about 42% of the time, and a customer-facing feature needs the
  second measure.
- **Budget the run:** a quick subset on each pull request that touches
  prompts, models or retrieval, the full suite nightly. Caching replies
  makes reruns cheap but hides run-to-run variation, so turn it off when
  you measure noise.

## Prompt versions

A prompt change is a deploy (topic 3). Some platforms keep prompts in a
registry with versions and labels, so a prompt can change without a code
release. As of December 2026, examples include Langfuse's prompt
management, which can link each version to the traces it produced, and
the Prompt Registry in the open-source MLflow, where a version never
changes once made and an alias such as `production` points at one.
Wherever prompts live, hold them to one rule: no version reaches users
before it passes the suite, and every eval result and trace records the
version, the model and the settings.

## Tools

Write an eval harness in a page of code, as the exercise does, or adopt
a framework. Open-source examples as of December 2026 include promptfoo,
configured in YAML, with recipes for CI; DeepEval, which plugs into pytest;
and Inspect, from the UK AI Security Institute and Meridian Labs, which
builds each eval from a dataset, a solver and a scorer. Ragas, met in topic
10, RAG, packages metrics such as faithfulness. Whichever you choose, keep
the dataset and graders in your repository, where they outlive the tool.

Sources: [Anthropic on agent evals](https://www.anthropic.com/engineering/demystifying-evals-for-ai-agents),
[Langfuse prompt management](https://langfuse.com/docs/prompt-management/overview),
[MLflow Prompt Registry](https://mlflow.org/docs/latest/genai/prompt-registry/),
[promptfoo in CI](https://www.promptfoo.dev/docs/integrations/ci-cd/),
[DeepEval](https://deepeval.com/docs/getting-started),
[Inspect](https://inspect.aisi.org.uk/).
