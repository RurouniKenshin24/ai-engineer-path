# What media costs

Attached files are billed as input tokens (topic 1, LLM fundamentals):
images and PDFs at the model's usual price, while audio can cost more per
token, as can images on Gemini's real-time Live models (as of December
2026). What matters is how many tokens a file becomes: that depends on its
pixels, pages or seconds, not its size in bytes.

## Images

On most models more pixels mean more tokens, up to a limit. As of December
2026, the three big providers count them in three ways:

- **Patches:** Anthropic charges a token for each 28 by 28 pixel patch,
  after shrinking the image to the model's limits: a long edge of 2,576
  pixels and 4,784 tokens on Claude 4.7 and later, 1,568 of each on older
  models. OpenAI's newer models count 32 by 32 patches and multiply by a
  factor set for each model.
- **Tiles:** older OpenAI models charge a base amount plus a fixed amount
  per 512 by 512 tile, and Gemini's image guide still gives 258 tokens per
  768 by 768 tile, without naming its models.
- **A budget:** Gemini 3 and 4 give each image a token budget, chosen
  with a media resolution setting, such as 280, 560 or the default 1,120.

For a one-megapixel photo the results are close:

```python
from math import ceil


def patches(width, height, side):
    """How many side x side squares it takes to cover an image."""
    return ceil(width / side) * ceil(height / side)


patches(1000, 1000, 28)              # 1,296 tokens at Anthropic
ceil(patches(1000, 1000, 32) * 1.2)  # 1,229 at OpenAI's gpt-6-astra
# Gemini 3 and 4: a budget of 1,120 by default
```

For a 12-megapixel phone photo, 4032 by 3024 pixels, they are not. It costs
at most 4,784 tokens on Anthropic's Claude 4.7 and later, at most 1,120 on
Gemini 3 and 4 by default, but about 14,400 on OpenAI's gpt-6-astra (the
model in its vision guide's tables) at its default detail level, which
keeps every pixel. Its `high` setting caps it near 3,000 tokens, and `low`
at about 230.

## Choosing the resolution

Pick the resolution yourself:

- **Downscale** to the smallest size at which your task works.
  Pixels the provider would shrink away still cost upload time; Anthropic
  recommends resizing before upload to cut latency.
- **Crop before you shrink.** A receipt cropped from a photo reads
  better, and costs less, than the whole photo shrunk until its print
  blurs.
- **Keep text legible.** Small print needs pixels: test sizes on your
  hardest images.
- **Use the setting** where there is one: OpenAI's `detail` and Gemini's
  media resolution trade fine detail for tokens.

## Documents and audio

A PDF costs its pages. As of December 2026, Anthropic estimates 1,500 to
3,000 tokens of text per page plus up to 1,568 for the page's image, and
Gemini 3 and 4 charge about 560 tokens per page by default. Send only the
pages you need.

Audio costs its length. As of December 2026, OpenAI's audio model holds a
minute in about 600 tokens of context but bills it as 1,200. Gemini counts
25 to 32 tokens per second, by model, and several models charge more per
audio token than per text token. So an hour of audio bills as roughly
72,000 to 115,000 tokens, at rates that can exceed text. A transcript of
that hour, at a typical 150 words a minute, is nearer 12,000. To ask many
questions about one recording, transcribe it once and reuse the text,
unless the questions are about tone, speakers or sounds, which a transcript
loses.

## Measure it

Formulas change by model, so count a real request with your provider's
counting endpoint and read each response's usage field (topic 1). The
exercise's made-up formula uses the patch counters' two ideas: shrink past
a maximum, then count squares.

Sources: [Anthropic vision](https://platform.claude.com/docs/en/build-with-claude/vision),
[Anthropic PDFs](https://platform.claude.com/docs/en/build-with-claude/pdf-support),
[OpenAI images](https://developers.openai.com/api/docs/guides/images-vision),
[OpenAI audio](https://developers.openai.com/api/docs/guides/audio-understanding),
[Gemini images](https://aistudio.google.com/docs/image-understanding?generate-content=true),
[Gemini media resolution](https://aistudio.google.com/docs/media-resolution?generate-content=true),
[Gemini audio](https://aistudio.google.com/docs/audio?generate-content=true),
[Gemini pricing](https://aistudio.google.com/docs/pricing?generate-content=true).
