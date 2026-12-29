# Sampling and determinism

The model gives probabilities; a decoding strategy turns them into one
chosen token. That choice is why the same prompt can produce different
replies, and why testing LLM code needs a different mindset from testing a
pure function.

## Greedy and sampled decoding

Greedy decoding always takes the most likely token. It is predictable, but
it tends to produce bland, repetitive text, and an early choice can never
be revisited. Sampling draws the next token at random, weighted by its
probability, so likely tokens win most of the time and less likely ones
some of the time. Chat products usually sample.

Three classic settings shape the draw:

- **Temperature** divides the logits before the softmax. Below 1 it
  sharpens the distribution towards the top tokens; above 1 it flattens it,
  which adds variety and the risk of odd choices. As it approaches 0,
  sampling approaches greedy decoding.
- **Top-k** keeps only the k most likely tokens and samples among them.
- **Top-p**, or nucleus sampling, keeps the smallest set of top tokens whose
  probabilities add up to at least p, and samples within that set. It
  adapts to the step: a confident step keeps few candidates, an uncertain
  one keeps many ([Holtzman et al.](https://arxiv.org/abs/1904.09751)).

```python
import math
import random


def sample(logits, temperature, rng):
    """Draw one token from {token: logit} at the given temperature."""
    if temperature == 0:
        return max(logits, key=logits.get)  # greedy
    weights = [math.exp(x / temperature) for x in logits.values()]
    return rng.choices(list(logits), weights=weights)[0]


logits = {"blue": 2.0, "grey": 1.0, "green": -1.0}
rng = random.Random(42)  # seeded, so this script repeats exactly
print([sample(logits, 1.0, rng) for _ in range(8)])
```

Names, ranges and defaults differ between APIs, and some current models
restrict these settings or refuse them. For example, as of December 2026,
[Anthropic's API](https://platform.claude.com/docs/en/build-with-claude/thinking/reference/configuration#sampling-parameters)
rejects temperature, top-p and top-k in its current version, and
[OpenAI's reasoning guide](https://developers.openai.com/api/docs/guides/reasoning)
warns that setting temperature or top-p on a reasoning request can make it
fail. Check the model's docs before you rely on a setting.

## Why temperature 0 is not a promise

The lowest temperature makes output far more repeatable, but providers do
not promise identical results for identical requests:
[Anthropic's glossary](https://platform.claude.com/docs/en/about-claude/glossary)
and [Google's Vertex AI docs](https://docs.cloud.google.com/vertex-ai/generative-ai/docs/learn/prompts/adjust-parameter-values)
both say so. One cause is numeric. Floating-point addition is not
associative, so the order of a sum changes its last digits, and a server
runs your request in a batch with other people's, whose size can change
how its sums are ordered. When two candidate tokens are nearly tied, that
tiny difference flips the choice, and every later token follows the new
path ([Thinking Machines](https://thinkingmachines.ai/blog/defeating-nondeterminism-in-llm-inference/)).
Providers also update models and serving systems over time.

## Designing for it

- **Treat output as a sample, not a function value.** Test properties, such
  as valid JSON, the fields you need or the facts you expect, rather than
  exact strings.
- **Measure quality as a pass rate** over many cases, and rerun a few times
  to see how much it moves.
- **Pin a model version** in production, and log the model and settings
  with every result, so a change in behaviour can be traced.
- **Store what you need to repeat.** If the same input must always get the
  same answer, save the first answer and serve it again: that is the only
  sure way.
- **In your own code, seed randomness** (as above), so that tests and
  experiments repeat.
