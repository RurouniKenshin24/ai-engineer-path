# Vision or OCR

Reading text from images is an old problem with mature tools. Optical
character recognition (OCR) engines, such as the open-source Tesseract or
cloud services like Google Cloud Vision and Azure Document Intelligence,
return the text with the position of each word on the page, and usually a
confidence score for each word. A vision-language model returns whatever
you ask for: the total, a JSON object, what the chart shows. Which one to
use, or how to combine them, is a common design question.

## What each does well

A vision model understands context. It can find the total on a crumpled
receipt whatever the layout, turn a table into rows, read a diagram, and
follow your instructions about what to return. That makes it often the
quickest way to build extraction over messy, varied documents.

Its failures are quieter. Providers' own docs list weak spots such as
small, rotated or low-quality images, non-Latin scripts, exact counts and
precise positions. And a misreading doesn't look like one. OCR shows a
garbled word, often with a low confidence score; a language model can
return a plausible, well-formatted value that isn't on the page, such as a
total with one digit wrong.

OCR is the reverse. It reads characters and knows nothing about what they
mean, and classic engines do best on clean, printed text. But its output is
predictable, its coordinates let you show or check where each value came
from, and an engine such as Tesseract runs on your own machine, so the
document never leaves it.

## Ways to combine them

- **Use the text you already have.** A PDF made by software, not by a
  scanner, contains its text. A PDF library reads it directly, for free
  and with no misread characters, though tables and columns can come out
  in an odd order. Send that text instead of page images when the layout
  and figures don't matter.
- **OCR first, model second.** Send the OCR text to a model to interpret.
  A receipt's text costs far fewer tokens than its photo, but the layout
  is lost and OCR errors pass straight through.
- **Vision first.** Send the image when the meaning is in the layout,
  handwriting, charts or photos.
- **Both at once.** Send the image with its OCR text, so the model can use
  the layout and has a second reading of the characters, or compare the
  model's values with the OCR text and flag any that differ.

## Check what comes back

Whichever you choose, check the extracted values with code before anyone
relies on them. Do the dates parse? Do the line items and the tax add up to
the total? Ask the model to return null for a field it can't read rather
than guess; an output schema (topic 4, Structured output and tool use) makes
that easier to enforce. Send what fails the checks to a person, or try again
with a tighter crop.

```python
from decimal import Decimal


def total_adds_up(receipt, tolerance=Decimal("0.01")):
    """Whether a model's reading of a receipt agrees with itself."""
    amounts = [item.get("amount") for item in receipt["items"]]
    if receipt.get("total") is None or None in amounts:
        return False  # a field the model couldn't read
    items = sum(Decimal(amount) for amount in amounts)
    tax = Decimal(receipt.get("tax") or "0")
    return abs(items + tax - Decimal(receipt["total"])) <= tolerance
```

Text in an image is input like any other. A photo, a screenshot or a page
can carry instructions aimed at the model, which OWASP lists as multimodal
prompt injection, and unlike text you can't escape it with delimiters
(topic 3, Prompt engineering). Treat what a model reads from an image as
untrusted data, and never let it trigger an action on its own.

Sources: [Tesseract](https://tesseract-ocr.github.io/tessdoc/),
[Google Cloud Vision OCR](https://cloud.google.com/vision/docs/ocr),
[Azure Document Intelligence Read](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/prebuilt/read),
[Anthropic vision limitations](https://platform.claude.com/docs/en/build-with-claude/vision#limitations),
[OpenAI vision limitations](https://developers.openai.com/api/docs/guides/images-vision),
[OWASP prompt injection](https://genai.owasp.org/llmrisk/llm01-prompt-injection/).
