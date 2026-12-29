# Templates and versions

In an application, nobody types the prompt. Fixed text, written and reviewed
once, is combined on each request with values that change: the user's
question, a retrieved document, the customer's name. Treat the fixed part as
code, because it is: it decides what your feature does.

## Templates

Keep each template in one place, with named placeholders for the parts that
change, and record which version it is and which model it was tested with:

```python
TRIAGE = {
    "id": "ticket-triage",
    "version": 4,
    "model": "example-model-2026-11-01",  # a pinned snapshot
    "template": (
        "You sort support tickets for {{product}}.\n"
        "Reply with one label: billing, bug, account or other.\n"
        "If none fits, reply other.\n"
        "\n"
        "{{ticket}}"
    ),
}
```

Pasting strings together goes wrong in a few predictable ways, and a small
renderer can rule out each one:

- **A missing value.** A typo or a missing key sends the raw placeholder,
  or the word `None`, to the model, which then improvises around it. Fail
  before the request instead, naming every missing value at once.
- **Filling twice.** If filled-in text is scanned for placeholders again, a
  user who types `{{product}}` into a ticket can pull other values into the
  prompt. Fill each placeholder once, in a single pass.
- **Clashing syntax.** Python's `str.format` reads every brace as part of a
  placeholder, so a JSON example in the template breaks it unless every
  brace is doubled. A distinct syntax such as `{{name}}`, the style that
  template engines like Jinja also use, avoids the clash.
- **Untrusted values.** Wrap text you didn't write in delimiters and escape
  them, as the previous page showed.

Put the stable text first and the changing values after it, since that is
the order prompt caching rewards (topic 1, LLM fundamentals). With a long
document among the values, keep the standing instructions first and still
end with the specific question, as the first page suggested.

## Versions

You can't tell from reading a prompt what a small change in wording will
do, so manage prompts the way you manage code:

- **Keep them in version control** and review changes like any other diff.
  OpenAI's guide recommends storing production prompts in application code,
  so that a prompt change is reviewed, tested and deployed like any other
  change. As of December 2026, OpenAI has also shut down its hosted reusable
  prompts. Whatever tool you use, the source of truth should be somewhere
  you control.
- **Log the version.** Record the prompt's id and version, the model and
  its settings with every request and every test result. When behaviour
  changes, you can then tell whether the prompt, the model or the input
  changed.
- **Pin the model, and treat an upgrade as a prompt change.** OpenAI's guide
  warns that even snapshots within one model family can behave differently,
  and Anthropic's says to test a technique measured on one model against
  your own evaluations before relying on it with another. Rerun your tests
  before you switch.
- **Roll out gradually.** Ship a new version behind a flag or a setting,
  compare it with the old one on a share of live traffic, and keep the old
  one ready to switch back to.

This topic's exercise builds the renderer: it fails on missing values, fills
in one pass, escapes untrusted text and lays out few-shot examples the same
way every time.

Sources: [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering),
[OpenAI on retiring prompt objects](https://developers.openai.com/api/docs/guides/prompting/migrate-from-prompt-object),
[Anthropic's prompting guide](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices).
