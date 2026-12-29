# Training set

Your team wants to fine-tune a small model to answer billing questions the way your best support
agents do. The help desk has exported 1,800 question-and-answer pairs. Some were pasted twice with
different capitals, some carry stray spaces and Windows line endings, a few have no answer and a
few run to pages. Before a tuning job can start, you need clean training data in the chat format
that trainers read, a validation set the model never trains on, and an estimate of what the job
will cost.

A supervised fine-tuning job learns from conversations shaped like the ones the model sees at run
time: a list of messages with roles, one conversation per line of a JSON Lines file. The field
names differ between providers and libraries; here a record is `{"messages": [...]}`, and each
message is a dict with a `"role"` (`"system"`, `"user"` or `"assistant"`) and a `"content"`
string.

## Task

The starter gives you the toy tokenizer from the Token budget exercise, `count_tokens(text)`, and
`TOKENS_PER_MESSAGE`. Use them as they are: the tests count tokens by the same rules. A record's
tokens are the sum, over its messages, of `TOKENS_PER_MESSAGE` plus `count_tokens` of the
message's content.

Write these five functions:

- `to_chat_records(pairs, system)` turns a list of `(question, answer)` pairs into records, in the
  same order. Each record holds a system message with the text `system`, left out when `system`
  is `None`, then the question as a user message and the answer as an assistant message. Copy the
  text as it is. Every record gets message dicts and a list of its own, so that changing one
  record never changes another.
- `clean(records, max_tokens)` returns new, cleaned records in their original order, and leaves
  the records passed in unchanged:
  - Normalise every message's content: apply Unicode NFC normalisation, turn `"\r\n"` and `"\r"`
    into `"\n"`, and strip whitespace from both ends. Whitespace inside the text stays as it is.
  - Drop a record if any of its messages is empty once normalised.
  - Drop a record whose tokens, counted after normalising, exceed `max_tokens`.
  - Drop a record that duplicates one kept earlier. Two records are duplicates when they have
    the same roles in the same order and their contents are equal once case is ignored (compare
    with `str.casefold`) and every run of whitespace counts as a single space. Keep the first,
    spelled as it is.
- `split(records, validation_share, seed)` returns `(training, validation)`. Validation gets
  `round(len(records) * validation_share)` records, using Python's `round`, chosen at random;
  training gets the rest. The same seed always gives the same split. Use a random generator of
  your own, seeded with `seed`: calling `split` must not change the state of the `random`
  module's global generator. Both lists keep the records in their original order, and the list
  passed in is left unchanged. Raise `ValueError` unless `0 <= validation_share < 1`.
- `estimate_training_cost(records, epochs, price_per_mtok)` returns
  `(training_tokens, cost_in_dollars)` for a job that trains on `records`, so pass it the
  training set, not the validation set. Each epoch trains on every token once, so
  `training_tokens` is the records' tokens times `epochs`. Every message counts, system and user
  included, whether or not the loss covers it: as of December 2026, Google Cloud and Amazon
  Bedrock bill supervised tuning by the tokens in the training data times the epochs, counted
  with the model's own tokenizer. `price_per_mtok` is in dollars per million training tokens,
  and the cost is not rounded. Raise `ValueError` if `epochs` is below 1 or `price_per_mtok` is
  negative.
- `to_jsonl(records)` returns the records as JSON Lines: one JSON object per line, and every line,
  the last one included, ends with `"\n"`. Write non-ASCII characters as they are, not as `\u`
  escapes. An empty list gives `""`.

## Examples

```python
pairs = [
    ("How do I get a refund?", "Open Billing, pick the charge and choose Refund."),
    ("how do I get a  REFUND?", "open billing, pick the charge and choose refund."),
    ("Can I pay by invoice?", "Yes, on the Business plan.\r\n"),
    ("Where is my receipt?", "   "),
]
records = to_chat_records(pairs, "Answer as the billing help desk.")
records[2]
# {"messages": [{"role": "system", "content": "Answer as the billing help desk."},
#               {"role": "user", "content": "Can I pay by invoice?"},
#               {"role": "assistant", "content": "Yes, on the Business plan.\r\n"}]}

clean(records, max_tokens=43)  # [the refund record, the invoice record]
# The second record duplicates the first, and the last has an empty answer.
# The invoice answer is now "Yes, on the Business plan.".
clean(records, max_tokens=40)  # [the invoice record]: the refund records need 43
```

```python
ten = to_chat_records([(f"Question {i}?", f"Answer {i}.") for i in range(10)], None)
training, validation = split(ten, 0.2, seed=7)
len(training), len(validation)  # (8, 2): the same two records every time the seed is 7
split(ten, 1.0, seed=7)         # raises ValueError
```

```python
estimate_training_cost(training, epochs=3, price_per_mtok=10.0)
# (384, 0.00384): 8 records of 16 tokens, trained 3 times, at $10 per million
estimate_training_cost(training, epochs=0, price_per_mtok=10.0)  # raises ValueError
```

```python
to_jsonl(to_chat_records([("Is the café open?", "Yes.")], None))
# '{"messages": [{"role": "user", "content": "Is the café open?"}, {"role": "assistant",
# "content": "Yes."}]}\n'  (one line, shown here in two parts)
to_jsonl([])  # ""
```

## Constraints

- At most 5,000 pairs or records, each text at most 20,000 characters long.
- `system` is `None` or a non-empty string.
- A record has only the key `"messages"`, holding at least one message.
- `max_tokens` is at least 1, and `epochs` is an integer.
