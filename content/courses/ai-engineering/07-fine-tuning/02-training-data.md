# Supervised fine-tuning data

Supervised fine-tuning (SFT) trains a model on example conversations that
end in the reply you want. The trainer renders each one with the model's
chat template, as a chat API does with a request (topic 1, LLM
fundamentals), and teaches the model to predict its tokens. Often only the
reply's tokens count towards the loss, so the model learns to write
answers, not questions, but that depends on the trainer and its settings.
As of December 2026, Hugging Face TRL counts every token of a messages
record unless you set its `assistant_only_loss` option, and only the
completion of a prompt-and-completion record.

## The format

As of December 2026, tuning services such as Google Cloud's and Amazon
Bedrock take JSON Lines: a text file with one JSON object, one whole
conversation, per line, and libraries such as TRL load the same files. A
common shape is a list of messages with roles, like a chat request:

```python
record = {
    "messages": [
        {"role": "system", "content": "Answer as the billing desk."},
        {"role": "user", "content": "Can I pay by invoice?"},
        {"role": "assistant", "content": "Yes, on the Business plan."},
    ]
}
```

The field names vary. As of December 2026, Gemini tuning on Google Cloud,
for example, wants `contents` with the roles `user` and `model`, and the
system prompt in a separate field, so keep your data in one shape and
convert it per target:

```python
def to_gemini(record):
    """Turn a messages record into Gemini's tuning format."""
    out = {"contents": []}
    for m in record["messages"]:
        part = {"text": m["content"]}
        if m["role"] == "system":
            out["systemInstruction"] = {"parts": [part]}
        else:
            role = "model" if m["role"] == "assistant" else "user"
            out["contents"].append({"role": role, "parts": [part]})
    return out
```

Examples should look like production traffic: the same system prompt,
input layout and tool definitions the tuned model will see at run time.
Google's guide gives an example: if the training inputs label their parts
`question:` and `context:`, production prompts need both labels, in the
same order.

## Where examples come from

- **Your logs.** Real inputs, with replies that people have checked and
  corrected. These match production best, but strip personal data first.
- **Experts.** People who do the task well write the replies, ideally
  following a written guide so that they agree with each other.
- **A larger model.** A strong model answers your real inputs, and you keep
  the answers that pass your checks. This is distillation.

## Distillation

Distillation trains a small student model to imitate a larger teacher. In
its classic form (Hinton et al., 2015), the student learns from the
teacher's probabilities for every possible answer, softened with a high
temperature, which carry more information than the right answer alone.
With hosted models you usually get only the text, so the common form is to
fine-tune the student on the teacher's replies. As of December 2026,
Amazon Bedrock, for example, automates this: you give prompts and pick a
teacher and a student.

Read the teacher's terms first. As of December 2026, OpenAI's business
terms forbid using its output to develop models that compete with OpenAI,
with narrow exceptions, and Anthropic's commercial terms forbid using its
services to train competing AI models.
Licences bind the rest of the recipe too: a dataset's licence can limit
what you may train on, and a tuned open-weight model stays bound by its
base model's licence (topic 6, Open models and frameworks).

## How many

Fewer than you might think, if they are good. As of December 2026, Google
recommends starting Gemini tuning with 100 examples and says quality
matters far more than quantity, and Amazon Bedrock needs at least 100
records to tune its Meta Llama models. Start in the hundreds, measure, and
add data where the model fails. If doubling the set no longer moves your
test score, more of the same data won't help.

Sources: [TRL SFT Trainer](https://huggingface.co/docs/trl/sft_trainer),
[Gemini tuning data](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning-prepare),
[Hinton et al.](https://arxiv.org/abs/1503.02531),
[Amazon Bedrock customization](https://docs.aws.amazon.com/bedrock/latest/userguide/custom-models.html),
[OpenAI business terms](https://openai.com/policies/services-agreement/),
[Anthropic commercial terms](https://www.anthropic.com/legal/commercial-terms),
[Amazon Bedrock data](https://docs.aws.amazon.com/bedrock/latest/userguide/model-customization-prepare.html).
