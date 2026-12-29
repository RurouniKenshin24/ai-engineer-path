# Chunk and cite

Your team is building a question-answering bot over the company's help centre. A search index
will return the passages most like each question; your job is the plumbing around it. Before
indexing, every page must be cut into chunks small enough to embed and to retrieve precisely,
without splitting a paragraph in half. At question time, the best chunks must go into the prompt
as numbered sources, within a fixed token budget, so that the model can cite them as `[1]`, `[2]`
and so on. And before the answer reaches a user, your code must check that each citation points
to a source that was actually sent: a model can cite `[7]` when it was given five.

## Task

The starter gives you the toy tokenizer from the Token budget exercise, `count_tokens(text)`. Use
it as it is: the tests count tokens by the same rules. Whitespace costs nothing in it, so texts
joined by whitespace cost the sum of their own tokens.

Write these three functions:

- `chunk(text, max_tokens, overlap_tokens)` returns the text's chunks, in order, as a list of
  strings:
  - Paragraphs are separated by blank lines: lines that are empty or hold only whitespace. Strip
    whitespace from both ends of each paragraph and drop empty ones. Keep the rest as it is,
    including single newlines inside a paragraph and spaces at the ends of its inner lines.
  - A paragraph whose tokens exceed `max_tokens` is split into pieces of whole words (runs of
    non-whitespace), joined by single spaces, each piece holding as many words as fit in
    `max_tokens`. From then on, each piece counts as a paragraph. A word of exactly `max_tokens`
    becomes a piece of its own; raise `ValueError` if one word alone exceeds `max_tokens`.
  - A chunk is its paragraphs joined by `"\n\n"`. Add paragraphs to the current chunk, in order,
    while its tokens stay within `max_tokens`. When the next paragraph doesn't fit, start a new
    chunk.
  - A new chunk first repeats the previous chunk's last paragraphs, so that a fact near a
    boundary appears whole in at least one chunk. Count back from the end of the previous chunk,
    taking paragraphs while their total stays within `overlap_tokens` and still leaves room in
    `max_tokens` for the paragraph that didn't fit; stop at the first one that fails either
    test. Then add that paragraph and carry on.
  - Text with no paragraphs gives `[]`. Raise `ValueError` unless `max_tokens` is at least 1 and
    `0 <= overlap_tokens < max_tokens`, even when the text is empty.
- `build_context(chunks, budget_tokens)` returns `(context, ids)`. `chunks` is a list of
  `(chunk_id, text)` pairs, best first, as a retriever returns them. Go through them in order:
  - Skip a chunk whose id is already in the context: merging two searches often returns the same
    chunk twice.
  - Otherwise, make the chunk the next source, numbered from 1, as the block `"[n] text"`, if the
    block's tokens fit in what is left of `budget_tokens`. If it doesn't fit, skip it and go on:
    a later, shorter chunk may still fit.

  The context is the blocks joined by `"\n\n"`, which cost nothing, and `ids[n - 1]` is the id of
  source `[n]`, so that a citation can be traced back to its chunk. When nothing fits, return
  `("", [])`. Raise `ValueError` if `budget_tokens` is negative.
- `check_citations(answer, source_count)` returns the source numbers the answer cites, each once,
  in ascending order. A citation is a pair of square brackets around one or more whole numbers
  separated by commas, such as `[2]` or `[1, 3]`, with spaces allowed around each number.
  Anything else in brackets, such as `[note]`, `[2a]`, `[]`, `[1-3]`, `[1 2]` or `[1,]`, is not
  a citation, and is ignored rather than raising an error. Raise `ValueError` if a cited number
  is not a source: below 1 or above `source_count`. An answer with no citations gives `[]`,
  which your app can treat as unsupported unless the answer is the agreed refusal.

## Examples

```python
doc = (
    "Refunds go back to the card you paid with.\n\n"   # A: 11 tokens
    "Most refunds arrive in five to ten days.\n\n"     # B: 11
    "Gift cards are refunded as store credit.\n\n"     # C: 12
    "Shipping fees are not refunded.\n\n"              # D: 8
    "Ask support if a refund is late."                 # E: 10
)
chunk(doc, 25, 0)
# [A + "\n\n" + B, C + "\n\n" + D, E]: adding C to A and B would make 34 tokens
chunk(doc, 25, 12)
# [A + "\n\n" + B, B + "\n\n" + C, C + "\n\n" + D, D + "\n\n" + E]: each chunk after
# the first repeats the paragraph before it
chunk(doc, 25, 11)
# [A + "\n\n" + B, B + "\n\n" + C, D + "\n\n" + E]: C (12 tokens) is too long to
# repeat in an overlap of 11
chunk("To cancel a plan,\nopen Billing and choose Cancel.", 10, 0)
# ["To cancel a plan, open Billing and", "choose Cancel."]: 15 tokens, split into words
```

```python
retrieved = [
    ("refunds.md#0", "Refunds go back to the card you paid with."),  # block: 14 tokens
    ("refunds.md#1", "Most refunds arrive in five to ten days."),    # 14
    ("gift-cards.md#0", "Gift cards are refunded as store credit."), # 15
    ("shipping.md#2", "Shipping fees are not refunded."),            # 11
]
build_context(retrieved, 39)
# ("[1] Refunds go back to the card you paid with.\n\n"
#  "[2] Most refunds arrive in five to ten days.\n\n"
#  "[3] Shipping fees are not refunded.",
#  ["refunds.md#0", "refunds.md#1", "shipping.md#2"])
# After two sources 11 tokens are left: the gift-card block (15) is skipped.
build_context(retrieved, 10)  # ("", [])
```

```python
check_citations("Refunds take five to ten days [2] and go to your card [1].", 3)  # [1, 2]
check_citations("Gift cards become store credit [1, 3][3].", 3)                   # [1, 3]
check_citations("I can't find that in the help centre.", 3)                       # []
check_citations("Refunds take a week [4].", 3)                                     # ValueError
```

## Constraints

- Texts are at most 100,000 characters long and use `"\n"` for line breaks.
- At most 1,000 chunks; each chunk's text is non-empty, and a repeated id always comes with the
  same text.
- `source_count` is at least 0.
