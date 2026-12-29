# Token budget

Your support chatbot sends the whole conversation to a model on every turn. Long chats start
failing once they outgrow the model's context window, and nobody can say what a conversation
costs. Before each call, the app should count the conversation's tokens, drop its oldest turns if
it is too long, and afterwards turn the token counts the provider reports into dollars.

Every model family has its own tokenizer. Here you use a toy one, so the numbers are easy to
check by hand.

## Task

The starter gives you `count_tokens(text)` and `TOKENS_PER_MESSAGE`. Use them as they are: the
tests count tokens by the same rules. A message is a dict with a `"role"` (`"system"`, `"user"`
or `"assistant"`) and a `"content"` string.

Write these four functions:

- `conversation_tokens(messages)` returns the tokens the messages use. Each message costs
  `TOKENS_PER_MESSAGE`, for the role and separators that wrap it, plus `count_tokens` of its
  content. An empty list uses 0.
- `fits(messages, limit)` returns `True` if the messages use at most `limit` tokens.
- `trim_to_fit(messages, limit)` returns a list that fits, made by dropping the oldest turns:
  - A turn starts at a `"user"` message and runs up to the next `"user"` message, so it holds a
    question and the replies to it. Drop whole turns, oldest first, and no more than needed.
  - A `"system"` message at the start is always kept, and stays first.
  - The last turn is never dropped. If the system message and the last turn alone do not fit,
    raise `ValueError`.
  - Always return a new list, and leave the list passed in unchanged. If the messages fit
    already, return a copy of the whole list.
- `estimate_cost(input_tokens, output_tokens, price_in_per_mtok, price_out_per_mtok)` returns the
  cost in dollars, not rounded. Each price is in dollars per million tokens. If any argument is
  negative, raise `ValueError`.

The caller passes as `limit` the context window minus the room it keeps for the model's reply, so
`fits` and `trim_to_fit` need not allow for the reply themselves.

## Examples

```python
count_tokens("Hello, world!")  # 6: "Hello" 2, "," 1, "world" 2, "!" 1
count_tokens("naïve café")     # 5: "na" 1, "ï" 1, "ve" 1, "caf" 1, "é" 1

chat = [
    {"role": "system", "content": "Answer in one sentence."},     # 4 + 7
    {"role": "user", "content": "Where is my parcel?"},           # 4 + 7
    {"role": "assistant", "content": "It left the depot today."}, # 4 + 8
    {"role": "user", "content": "When will it arrive?"},          # 4 + 6
]
conversation_tokens(chat)  # 44
fits(chat, 44)             # True
fits(chat, 43)             # False
trim_to_fit(chat, 44)      # a copy of all four messages
trim_to_fit(chat, 30)      # [the system message, "When will it arrive?"]: 21 tokens
trim_to_fit(chat, 20)      # raises ValueError: those two alone need 21
```

```python
estimate_cost(1_200, 300, 3.0, 15.0)  # 0.0081: 0.0036 for input, 0.0045 for output
estimate_cost(0, 0, 3.0, 15.0)        # 0.0
estimate_cost(-1, 300, 3.0, 15.0)     # raises ValueError
```

## Constraints

- Only the first message can have the role `"system"`, and the message after it, or the first
  message if there is no system message, has the role `"user"`.
- A conversation has at most 200 messages, each at most 2,000 characters long.
- `limit` is at least 0.
