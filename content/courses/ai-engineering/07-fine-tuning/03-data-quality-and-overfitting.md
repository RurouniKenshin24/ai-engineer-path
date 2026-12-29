# Data quality and overfitting

A model learns its examples' mistakes as faithfully as their good parts,
so the data decides most of what you get.

## Good examples

- **Correct.** Every reply is one you would be happy to ship. A wrong
  label or a lazy answer is taught as carefully as the rest.
- **Consistent.** One format, one tone, one rule for each kind of case. If
  two people label the same case differently, the model learns to guess.
- **Representative.** The real mix of inputs: the common cases, the hard
  ones, and those it should decline or pass to a person, not only the
  easy ones that are quick to write.
- **Safe to learn.** Remove personal data and secrets. Models can repeat
  text they were trained on: researchers extracted names, phone numbers
  and email addresses from GPT-2's training data (Carlini et al.).

## Mechanical cleaning

Some checks need no judgement, so code should run them on every record:

- **Normalise text.** Trim the ends, turn Windows line endings into `\n`,
  and apply Unicode NFC normalisation, because two strings that look the
  same can differ: "é" can be one code point, or "e" plus a combining
  accent.
- **Remove duplicates.** A repeated example counts several times in every
  epoch, and copies that land in both the training and the validation set
  make the validation score reward memory. So deduplicate before you
  split. Rewordings of the same question need fuzzier matching, such as
  comparing embeddings (topic 8, Embeddings and semantic search).
- **Mind the length.** Services cap the tokens per example, and libraries
  cut long ones. As of December 2026, Gemini tuning on Google Cloud allows
  131,072, Amazon Bedrock up to 16,000 for its Meta Llama models, and TRL
  by default cuts sequences at 1,024 tokens and keeps the start, which can
  cut off the reply, the very part the model should learn. Drop or shorten
  over-long examples yourself.
- **Check the structure.** Every record should have the roles you expect
  and end with the reply:

```python
def problems(record):
    """List what is wrong with one messages record."""
    messages = record.get("messages") or []
    found = []
    if not messages or messages[-1]["role"] != "assistant":
        found.append("does not end with an assistant reply")
    if any(not m["content"].strip() for m in messages):
        found.append("has an empty message")
    return found
```

## Three sets

Split the cleaned data with a fixed random seed, so that a rerun gets the
same split:

- **Training:** what the model learns from.
- **Validation:** held out from training. The trainer reports the model's
  loss on it as training goes, and you use it to choose how long to train.
  Google's tuning guide strongly recommends providing one.
- **Test:** untouched until the end. Because you chose the checkpoint by
  its validation score, only the test set still gives an unbiased score.

## Overfitting

Training loss says how well the model predicts its training examples;
validation loss, how well it predicts examples it has not seen. Early on
both fall. When training loss keeps falling but validation loss turns
upwards, the model has started to memorise its examples instead of
learning the pattern. It overfits: replies echo training phrases, and
inputs worded differently trip it up.

```python
def best_epoch(validation_loss):
    """Return the epoch, counted from 1, with the lowest validation loss."""
    lowest = min(validation_loss)
    return validation_loss.index(lowest) + 1


best_epoch([1.92, 1.41, 1.38, 1.47, 1.63])  # 3: it rises afterwards
```

The usual remedies are fewer epochs, or keeping the checkpoint from the
best epoch (early stopping), a lower learning rate, more varied data, and
fewer trainable parameters, such as a lower LoRA rank (next page). The
opposite, underfitting, shows as both losses still high: train longer.
And a lower loss is not the goal itself: the last page measures the task.

Sources: [Carlini et al.](https://arxiv.org/abs/2012.07805),
[Gemini supervised tuning](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning),
[Gemini tuning data](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning-prepare),
[Amazon Bedrock data](https://docs.aws.amazon.com/bedrock/latest/userguide/model-customization-prepare.html),
[TRL SFT Trainer](https://huggingface.co/docs/trl/sft_trainer).
