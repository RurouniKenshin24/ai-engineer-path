# Testing prompts

A prompt change is a code change with an awkward property: reading it
doesn't tell you what it will do. Rewording or reformatting a prompt without
changing its meaning can move results a long way. One study found accuracy
differences of up to 76 points from formatting alone, on an open model given
few-shot prompts (Sclar et al.), and Google's guide notes that phrasings
which mean the same thing can get different answers. So judge a prompt by
what it does on many inputs, not by how well it reads.

## Build the cases first

Before tuning anything, write down what a good result is and collect cases
to check it on; Anthropic's docs put this step before any prompt
engineering.

- **Real inputs.** Start with a few dozen taken from logs or written to
  look like them. Include the ordinary cases and the awkward ones: empty,
  very long, ambiguous, off-topic, and hostile inputs that try to override
  your instructions.
- **A check for each case.** For a classifier, the expected label. For free
  text, a list of properties: mentions the refund window, stays under 100
  words, promises no delivery date. Check with code whatever code can check:
  labels, valid JSON, length, required words. For qualities such as tone, a
  grading model with a written rubric can help, once you have compared its
  verdicts with your own (topic 14, Evals and LLMOps, goes deeper).
- **A held-out part.** Tune the prompt on some of the cases and confirm on
  others you haven't looked at, or you will fit the prompt to your tests.

## Compare versions fairly

Run both versions on the same cases, with the same model and settings, and
compare them case by case. Output varies from run to run (topic 1, LLM
fundamentals), so run each case more than once, or at least rerun the ones
that flip.

```python
def disagreements(cases, run_a, run_b, passes):
    """Return the cases that only A passes and those only B passes."""
    only_a, only_b = [], []
    for case in cases:
        a_ok = passes(case, run_a(case))
        b_ok = passes(case, run_b(case))
        if a_ok and not b_ok:
            only_a.append(case)
        elif b_ok and not a_ok:
            only_b.append(case)
    return only_a, only_b
```

The cases where the two versions disagree are the ones worth reading; cases
both pass, or both fail, say nothing about which is better. Be wary of small
samples. With 10 cases, one case is 10 percentage points. Even with 50, a
measured pass rate of 80% (40 cases) fits a true rate anywhere from about
67% to 89%, by a standard 95% confidence interval (the Wilson interval). A
lead of a case or two is noise until more cases confirm it.

## Keep testing

Rerun the cases whenever the prompt, the model or the settings change, and
in continuous integration, so that a drop in the pass rate fails the build.
Turn every failure you find in production into a new case. Offline cases
can't tell you everything: an A/B test that sends a share of live traffic
to the new version, with the version logged on each request, shows how real
users respond.

This topic's project starts that habit: a small playground that runs two
prompts over the same ten inputs and saves every result, so that you can
compare them side by side and come back to them later.

Sources: [Sclar et al.](https://arxiv.org/abs/2310.11324),
[Google's prompting guide](https://aistudio.google.com/docs/prompting-strategies),
[Anthropic on building tests](https://platform.claude.com/docs/en/test-and-evaluate/develop-tests).
