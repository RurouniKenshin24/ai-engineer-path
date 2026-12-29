# Evaluating and costing a tuned model

## Measure before you train

Build the test set first, with the habits of topic 3, Prompt engineering:
real inputs, a check for each, and none of them in the training or
validation data. Then score the baselines the tuned model has to beat: the
same base model with your best prompt, with few-shot examples, and perhaps
a larger model. Without them a good score proves nothing. A tuned model
that only matches a well-prompted one has bought you nothing but upkeep.

Run every system on the same cases, with the same checks and settings, and
keep every output, so that you can read the cases where they disagree.

```python
def report(results):
    """Print each system's pass rate on the same test cases."""
    for name, passed in results.items():
        rate = sum(passed) / len(passed) if passed else 0.0
        print(f"{name:<16} {rate:6.1%}  ({sum(passed)}/{len(passed)})")


report({
    "prompted": [True, False, True, True],
    "few-shot": [True, True, False, True],
    "tuned": [True, True, True, True],
})
```

Four cases is far too few, of course: as topic 3 showed, even 50 leave
a wide margin of error.

## What to check after training

- **The task.** The test score against the baselines, and the failures:
  read them, as some reveal gaps in the data.
- **The format.** How often the output parses, has the right fields and
  stays within length, if format was the point.
- **What it forgot.** Training on a narrow task can erode skills the model
  had, which is called catastrophic forgetting. Keep a few dozen general
  questions and run them before and after.
- **Safety.** Qi et al. (2023) broke GPT-3.5 Turbo's safety training by
  fine-tuning it on just 10 harmful examples, and found that even harmless
  training data weakened it, though less. Rerun your refusal and abuse
  cases.
- **Brittleness.** A tuned model can come to depend on the exact prompt it
  was trained with. Try reworded inputs and the real production prompt.

## What it costs

Hosted supervised tuning is usually priced per training token: the tokens
in the training set times the number of epochs, at a price per million.
As of December 2026, Google and Amazon both state that formula, and
Google's prices for supervised tuning are $10 per million training tokens
on Gemini 3.5 Flash and $3 on Gemini 3.5 Flash-Lite. So 2,000 examples of
800 tokens, trained for 3 epochs, are 4.8 million training tokens: $48, or
$14.40. Some tuning is billed by the hour instead, such as reinforcement
fine-tuning of gpt-oss-20b on Amazon Bedrock.

Training is often the small part:

- **Serving.** A tuned model can cost more to run than its base. As of
  December 2026, Google charges 1.5 times the base price for some tuned
  Gemini models outside its global region, and Amazon Bedrock charges a
  monthly fee to store each custom model.
- **Your own GPUs.** For an open model you pay for the hardware hours to
  train, which LoRA and QLoRA cut, and then you serve it yourself.
- **People and upkeep.** Writing and reviewing examples, running the
  evaluations, and training again when the base model retires or your
  data changes.

The usual pay-off is a cheaper model per request, so work out when the
one-off cost comes back:

```python
def break_even(one_off_cost, saving_per_request):
    """Requests before a one-off cost pays for itself, or None."""
    if saving_per_request <= 0:
        return None  # it never pays for itself
    return one_off_cost / saving_per_request
```

This topic's exercise prepares a training set and prices a job; its
project tunes a small open model with LoRA and compares it with a
prompted baseline.

Sources: [Qi et al.](https://arxiv.org/abs/2310.03693),
[Gemini supervised tuning](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning),
[Google Cloud pricing](https://cloud.google.com/gemini-enterprise-agent-platform/generative-ai/pricing),
[Amazon Bedrock customization](https://docs.aws.amazon.com/bedrock/latest/userguide/custom-models.html),
[Amazon Bedrock pricing](https://aws.amazon.com/bedrock/pricing/).
