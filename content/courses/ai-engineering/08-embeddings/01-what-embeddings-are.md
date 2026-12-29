# What embeddings are

An embedding is a list of numbers, a vector, that stands for a piece of
content. An embedding model reads a text, or on some models an image or a
short clip of audio, and returns a vector of a fixed size, such as 1,024
numbers, however long the input was. The model is trained so that inputs
with similar meanings get vectors that point in similar directions. "How do
I get my money back?" and "refund policy" share no words, yet their vectors
should land close together, closer than "refund policy" and "privacy
policy", which share one.

## How they are made

Most text embedding models today are transformers, the same family of
networks as most chat models, and many are built from one. Instead of
generating text, they pool what they computed over the whole input into
one vector, for example by averaging the tokens' vectors.
Training pulls together pairs that belong together, such as a question and
its answer or two paraphrases, and pushes unrelated texts apart.

So what counts as similar is learned from those pairs, and a model trained
on web text may not know your internal jargon or product codes. The
individual numbers rarely mean anything you can name; only comparisons
between vectors from the same model do.

## Getting them

An embeddings endpoint is called like any model API (topic 2, Calling LLM
APIs): it takes a batch of inputs and returns one vector per input, in
order, with the input tokens it billed. Prices, limits and options differ by
provider and model. As of December 2026:

- **Price:** per million input tokens, OpenAI's text-embedding-3-small
  costs $0.02 and text-embedding-3-large $0.13, and Google's
  gemini-embedding-2 $0.20 for text. Anthropic has no embedding model of
  its own and points to Voyage AI, whose voyage-4-lite costs $0.02 and
  voyage-4-large $0.12. Open-weight models (topic 6, Open models and
  frameworks), run with libraries such as Sentence Transformers, cost only
  your hardware.
- **Input limit:** 8,192 tokens per input on OpenAI's text-embedding-3
  models and on gemini-embedding-2, 32,000 on Voyage's 4 series. Some cut a
  longer input off without an error: Voyage does by default, and the small
  open model all-MiniLM-L6-v2 stops reading after 256 word pieces. Long
  documents are split into chunks first (topic 10, RAG).
- **Queries and documents:** a short question and the passage that answers
  it are different kinds of text, and some models want to know which they
  are reading: Voyage through `input_type` (`query` or `document`),
  gemini-embedding-001 through `task_type` (such as `RETRIEVAL_QUERY`) and
  gemini-embedding-2 through a task prefix in the text. Many open models
  expect prefixes too, which Sentence Transformers adds in `encode_query`
  and `encode_document`. Leaving them out can hurt retrieval.

## One model per collection

Vectors from different models live in different spaces, so comparing them
means nothing, even when they have the same dimension. Store each vector
with the model, version and settings that made it, and when you change
model, embed everything again. (As of December 2026, Voyage is an exception:
it states that vectors from voyage-4-large, voyage-4, voyage-4-lite and
voyage-4-nano are compatible with each other.) A cache keyed on all of those
settings, the input type included, stops you paying twice for one text:

```python
import hashlib


def cache_key(model: str, dims: int, kind: str, text: str) -> str:
    """One key per vector: change any part and it needs a new one."""
    parts = "\x1f".join([model, str(dims), kind, text])
    return hashlib.sha256(parts.encode()).hexdigest()
```

## What they miss

A vector compresses meaning, and some details get lost: exact identifiers
and error codes, numbers and dates, and sometimes negation, so "refundable"
and "not refundable" can sit close together. Keyword search catches much of
this (page 4). Guard stored vectors as closely as the text itself: a 2023
study recovered 92% of 32-token inputs word for word from their embeddings.

Sources: [OpenAI embeddings](https://developers.openai.com/api/docs/guides/embeddings),
[OpenAI pricing](https://developers.openai.com/api/docs/pricing),
[Gemini embeddings](https://aistudio.google.com/docs/embeddings?generate-content=true),
[Gemini pricing](https://aistudio.google.com/docs/pricing?generate-content=true),
[Anthropic embeddings](https://platform.claude.com/docs/en/build-with-claude/embeddings),
[Voyage embeddings](https://docs.voyageai.com/docs/embeddings),
[Voyage pricing](https://www.mongodb.com/docs/voyageai/management/billing/),
[all-MiniLM-L6-v2](https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2),
[Sentence Transformers](https://sbert.net/docs/package_reference/sentence_transformer/SentenceTransformer.html),
[Morris et al., embedding inversion](https://arxiv.org/abs/2310.06816).
