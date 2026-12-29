# Open-weight and hosted models

Every model this course has called so far runs on its provider's servers.
A model's weights, or parameters, are the numbers it learned in training.
An open-weight model's weights are published as files, so you can run it
on your own laptop, servers or cloud account, within the terms of its
licence.

## Open weights are not open source

"Open" is used loosely, so be exact:

- **Hosted only, or closed weights.** You reach the model only through an
  API or an app. Most frontier models are sold this way.
- **Open weights.** The weights are downloadable, but the training data,
  and often the training code, are not, and the licence may limit who can
  use the model and for what.
- **Open source.** The Open Source Initiative's Open Source AI Definition
  1.0 also asks for the freedom to use, study, modify and share the model
  for any purpose, the complete code to train and run it, and enough
  information about the training data for a skilled person to build a
  substantially equivalent system, though not always the data itself.
  Ai2's OLMo models, released with their data and code, are among the few
  that go this far.

## The licence decides what you may do

Open-weight licences fall into three rough groups. As of December 2026:

- **Permissive,** such as Apache 2.0 or MIT: use, change and redistribute,
  commercially too, as long as you keep the licence and notices. The open
  Qwen3 models, OpenAI's gpt-oss, Google's Gemma 4, Mistral Small 3.2 and
  DeepSeek-R1 are examples.
- **Custom, with conditions.** Meta's Llama 4 licence requires a separate
  licence from Meta for companies with more than 700 million monthly
  active users at its release, binds users to an acceptable use policy,
  and asks products built on it to show "Built with Llama". Gemma models
  before Gemma 4 also had custom terms. The Open Source Initiative says
  Llama's licence isn't open source, since it restricts who may use the
  model and how.
- **Non-commercial or research-only,** such as Creative Commons BY-NC:
  fine for experiments, not for a product.

A fine-tuned, quantized or merged copy is still bound by its original's
licence, whatever its own page says. Read the licence text, not just its
name, and for a product, ask someone who knows licensing.

## Choosing between them

Open weights give you control. Your data need never leave machines you
run, which can settle a privacy or residency question. The model can't
change or be retired under you, you can fine-tune it (topic 7,
Fine-tuning), and you pay for hardware instead of tokens, which suits
steady, heavy traffic.

Hosted models give you capability without operations. The strongest
models have mostly been hosted only: in March 2026, Stanford's AI Index
put the top closed model about 50 rating points (3.3%) ahead of the top
open one on the Arena leaderboard, and in May 2026 Epoch AI put the best
open-weight models about four months behind. The provider also runs
scaling and uptime.

Open weights don't oblige you to host anything. Many companies serve
them through per-token APIs, and Hugging Face's Inference Providers route
requests to several. Hosts may run one model at different precisions on
different inference software. As of December 2026, OpenRouter, which
routes to many, reports that a model's tool calls especially can differ
noticeably between hosts. As in topic 1, LLM fundamentals, decide with
your own test cases.

Sources: [OSI Open Source AI Definition](https://opensource.org/ai/open-source-ai-definition),
[OSI on the Llama licence](https://opensource.org/blog/metas-llama-license-is-still-not-open-source),
[Llama 4 licence](https://www.llama.com/llama4/license/),
[Gemma 4 under Apache 2.0](https://opensource.googleblog.com/2026/03/gemma-4-expanding-the-gemmaverse-with-apache-20.html),
[Ai2 OLMo](https://allenai.org/olmo),
[AI Index 2026](https://hai.stanford.edu/ai-index/2026-ai-index-report/technical-performance),
[Epoch AI](https://epoch.ai/data-insights/open-closed-eci-gap),
[Hugging Face Inference Providers](https://huggingface.co/docs/inference-providers/index),
[OpenRouter provider routing](https://openrouter.ai/docs/guides/routing/provider-selection),
[OpenRouter provider variance](https://openrouter.ai/blog/announcements/provider-variance-introducing-exacto/).
