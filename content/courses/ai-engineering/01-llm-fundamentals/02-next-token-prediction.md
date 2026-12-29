# Next-token prediction

At its core, a large language model does one thing. Given a sequence of
tokens, it produces a score for every token in its vocabulary: how likely
that token is to come next. A softmax turns the raw scores, called logits,
into probabilities that add up to one. Chat, code, summaries and tool calls
are all built by repeating that single step.

## Generation is a loop

To write a reply, the system picks one token from the distribution, appends
it to the sequence and runs the model again. The new token is now part of
the context for the next step. The loop ends when the model produces a
special end-of-sequence token, when the text matches a stop sequence you
set, or when it reaches the maximum number of output tokens.

```python
def generate(next_probs, tokens, max_new, end="<end>"):
    """Greedy decoding: always take the likeliest next token."""
    out = []
    for _ in range(max_new):
        probs = next_probs(tokens + out)  # {token: probability}
        best = max(probs, key=probs.get)
        if best == end:
            break
        out.append(best)
    return out
```

A chat request works the same way. The provider renders your system prompt
and messages into one token sequence, with special tokens marking where
each message starts and ends and who wrote it, then lets the model continue
from the point where the assistant's reply begins. A reply that stops at
the output limit is cut off mid-sentence. Responses say why generation
stopped, so check that field before you trust a reply as complete.

## Where the behaviour comes from

A base model is pretrained on a very large body of text to predict the next
token. That makes it good at continuing text, but not at following
instructions. Post-training, such as fine-tuning on example conversations
and reinforcement learning from human or automated feedback, turns it into
an assistant that answers questions, follows formats, declines some
requests and calls tools. Underneath, it still predicts tokens; it has
learned which continuations people prefer.

Many current models can also reason before they answer. They are trained
to write intermediate reasoning tokens first, sometimes hidden from you,
and those tokens are generated, counted and billed like any other output.

## What follows for engineers

- **The model has no memory between requests.** Within a request it sees
  only the tokens in its context. A chatbot seems to remember because the
  earlier turns are sent again each time, by your code or by a provider
  that stores the conversation for you.
- **Output is serial.** Each output token depends on the ones before it,
  so output is produced step by step, while the input can be processed
  largely in parallel. Serving tricks such as speculative decoding speed the
  steps up but do not remove them. Long replies are slow, and output
  usually costs more per token than input.
- **Fluent is not the same as true.** The model produces likely text, so it
  can state a wrong fact or invent a source with complete confidence. Put
  the facts it needs into the context, ask for sources you can check, and
  verify anything your code acts on.
- **Everything in the context steers it.** Instructions, examples,
  retrieved documents and earlier turns all shape the next token, so what
  you put in, and where, changes what comes out. Topic 3, Prompt
  engineering, builds on this.

Read more: the Hugging Face LLM Course's
[deep dive into text generation](https://huggingface.co/learn/llm-course/chapter1/8).
