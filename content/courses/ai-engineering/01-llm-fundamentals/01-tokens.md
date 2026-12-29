# Tokens

A language model never sees your characters or words. Before text reaches
it, a tokenizer cuts the text into pieces called tokens and maps each piece
to a number from a fixed vocabulary. The model reads a sequence of those
numbers and produces more of them, which the tokenizer turns back into
text.

## What a token is

Most tokenizers learn their vocabulary from data. Byte-pair encoding (BPE),
a common method, starts from single bytes or characters and keeps merging
the pair that appears most often in a large sample of text, until the
vocabulary reaches a chosen size: tens of thousands of entries, up to a few
hundred thousand. Common words become a single token, often together with
the space before them. Rare words, names, long numbers, code and many
non-English scripts break into several pieces. Byte-level tokenizers keep
all 256 possible byte values in the vocabulary, so they can encode any
text at all, even text unlike anything they were trained on.

Two consequences matter every day:

- **Tokens are not words.** Punctuation, digits, indentation in code and
  emoji can cost more than they look. The same sentence in another language
  often takes more tokens than in English.
- **Each model family has its own tokenizer.** The same prompt gives a
  different count on different providers' models, and sometimes on two
  generations from one provider.

Rules of thumb are fine for rough sizing, as long as you treat them as
rough. For English text, OpenAI's help pages suggest about four characters,
or three-quarters of a word, per token, and Google's Gemini docs give a
similar figure. Such ratios shift with the tokenizer: Anthropic notes that
the one in its Claude 4.7 and later models produces about 30% more tokens
for the same text than the one before it. (Figures as of December 2026.)

## Why tokens matter

Nearly every limit and price you will meet is counted in tokens:

- **The context window:** the most a single request can hold.
- **The output limit:** the longest reply a request may produce.
- **The price:** quoted per million input tokens and per million output
  tokens.
- **Rate limits:** often set in tokens per minute as well as requests per
  minute.
- **Latency:** the model writes its reply one token at a time.

## Counting them

For an exact count, use the model's own tokenizer. Providers publish
tokenizer libraries or offer an endpoint that counts the tokens of a
request before you send it, and every response reports the tokens it
actually used in a usage field. Log that field: it is the ground truth for
cost and for spotting prompts that have grown.

Before a request, a cheap estimate is often enough to decide whether to
trim:

```python
def rough_tokens(text: str, chars_per_token: float = 4.0) -> int:
    """A rough guess for English prose; never use it for billing."""
    return round(len(text) / chars_per_token)
```

Remember the parts you do not type. Chat messages are wrapped in special
tokens that mark each role, so a conversation costs a little more than its
text; tool definitions, images and documents count as input too. The
exercise for this topic practises this bookkeeping with a toy tokenizer, so
every count can be checked by hand.

Sources: [OpenAI on tokens](https://help.openai.com/en/articles/4936856-what-are-tokens-and-how-to-count-them),
[Anthropic token counting](https://platform.claude.com/docs/en/build-with-claude/token-counting),
[Gemini tokens](https://aistudio.google.com/docs/tokens),
[Hugging Face chat templates](https://huggingface.co/docs/transformers/chat_templating).
