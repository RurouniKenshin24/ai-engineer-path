# The Hugging Face Hub

Most open-weight models, and many datasets used to train and test them,
are published on the Hugging Face Hub: as of December 2026, over three
million models and a million datasets, plus Spaces, small demo apps.
Ollama and the cloud platforms keep catalogues of their own, but the Hub
is the usual starting point.

## Repositories and revisions

Every model and dataset is a Git repository, with commits, branches and
tags. A repository can change after you have tested it: a fixed tokenizer,
new weights, an edited licence. So pin the full commit hash in code and
record it with your results; `main` means only whatever is there today.

## Model cards

A model's `README.md` is its model card, an idea from Mitchell and
colleagues' paper "Model Cards for Model Reporting". A YAML block at the
top holds metadata the Hub can filter on, such as the `license`, the
`base_model` it was derived from and the `datasets` it was trained on. The
text should cover intended uses, limitations and biases, training data and
evaluation results. Before you build on a model, read the card for:

- **The licence.** For a fine-tune or a quantized copy, check the base
  model's licence as well. A custom licence shows either under its own
  identifier, such as `gemma` or `llama3.1`, or as `other`, with a name
  and a link.
- **What it is for:** its languages and context length, whether it is a
  base model or an instruction-tuned one, and the chat template it
  expects.
- **Evaluation claims.** Scores on a card are usually the publisher's own,
  on benchmarks the publisher chose. Treat them as a reason to test, not
  as a result.

Dataset repositories work the same way: you pin them by commit, some are
gated, and their licences limit what you may train or test on. Their cards
should say where the data came from, under what licence, with what biases,
and whether it holds personal information.

## Gated repositories

Some repositories are gated: you accept the publisher's terms in the
browser, sharing your username and email address and sometimes waiting for
approval, then download with an access token. As of December 2026, Meta's
Llama and Google's Gemma 3 repositories work this way. Access can be
withdrawn at any time, so keep your own copy of the files you ship.

## Downloading safely

A model file can carry code. Older PyTorch checkpoints (`.bin` or `.pt`)
are Python pickles, and loading a pickle can run any code its author
chose. Since version 2.6, PyTorch's `torch.load` refuses most of that by
default (`weights_only=True`), but older versions and other loaders don't.
The Hub scans pickles, but says its scan isn't foolproof. Prefer the
`safetensors` format, which holds only tensors and a small header, so
loading it runs nothing. Some models also ship Python code of their own,
which Hugging Face's Transformers library runs only if you pass
`trust_remote_code=True`. Its security policy says to read that code first
and to pin the revision you read. Keep the library current too: before
version 5.3.0, a malicious config could get code past that check.

This sketch, for `huggingface_hub` version 2.8 (December 2026), refuses
unapproved licences and pins the commit it checked:

```python
from huggingface_hub import HfApi, hf_hub_download

ALLOWED = {"apache-2.0", "mit"}  # whatever your lawyers approved


def fetch(repo_id, filename):
    """Check the card's licence, pin today's commit, then download."""
    info = HfApi().model_info(repo_id)
    card = info.card_data  # None when the card has no metadata
    licence = card.license if card else None
    if licence not in ALLOWED:
        raise ValueError(f"{repo_id}: licence {licence!r} needs review")
    path = hf_hub_download(repo_id, filename, revision=info.sha)
    return info.sha, path  # keep the commit with your results
```

Metadata is only what the publisher typed, so a check like this is a
filter, not a legal review. A missing licence is treated like a wrong one:
a person reads it first.

Sources: [Hub documentation](https://huggingface.co/docs/hub/index),
[model cards](https://huggingface.co/docs/hub/model-cards),
[licences](https://huggingface.co/docs/hub/repositories-licenses),
[dataset cards](https://huggingface.co/docs/hub/datasets-cards),
[gated models](https://huggingface.co/docs/hub/models-gated),
[gated datasets](https://huggingface.co/docs/hub/datasets-gated),
[pickle scanning](https://huggingface.co/docs/hub/security-pickle),
[PyTorch 2.6](https://pytorch.org/blog/pytorch2-6/),
[downloading files](https://huggingface.co/docs/huggingface_hub/guides/download),
[Transformers security policy](https://github.com/huggingface/transformers/blob/main/SECURITY.md),
[CVE-2026-4372](https://github.com/advisories/GHSA-29pf-2h5f-8g72),
[Mitchell et al.](https://arxiv.org/abs/1810.03993).
