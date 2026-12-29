# When to fine-tune

Fine-tuning continues a model's training on examples of your own, so that
what they show ends up in its weights. Prompting (topic 3, Prompt
engineering) and retrieval change only the context. Each of the three
suits different work.

## Three ways to change a model's behaviour

- **Prompting** is the cheapest to try and to change: edit the text and
  rerun your test cases.
- **Retrieval** finds relevant text at request time and adds it to the
  prompt: retrieval-augmented generation, or RAG (topic 10, RAG). It
  supplies knowledge: facts that are private, that change, or that an
  answer must cite. Update the documents and the next answer uses them.
- **Fine-tuning** changes the model itself. It suits behaviour that is hard
  to describe but easy to show: a house style, a strict output format, a
  narrow classification or extraction task, a set way of handling awkward
  inputs. It is a poor way to add facts. A model tuned on last month's price
  list still answers from it, can't say where an answer came from, and may
  make more confident mistakes: one study found that models learn new facts
  from fine-tuning slowly, and hallucinate more as they do (Gekhman et al.,
  2024).

A sensible order is to prompt first and measure. Add retrieval when the gap
is missing knowledge. Fine-tune when the prompt is as good as you can make
it and the behaviour is still not consistent enough, or costs too much.
OpenAI's guide says prompt engineering may be all you need, and Google's
says tuning suits tasks a clear prompt can't get right consistently. The
three also combine: a tuned model can read retrieved documents.

## When it pays off

- **Consistency.** Hundreds of examples of the exact format or tone can
  hold a model to it more reliably than a paragraph of instructions.
- **Shorter prompts.** Behaviour learned in training needs no long system
  prompt or examples on every request, which cuts input tokens and the time
  to the first token (topic 1, LLM fundamentals).
- **A smaller model.** The biggest saving often comes from teaching a
  small, fast model one narrow task that would otherwise need a large one.
  Training it on a larger model's answers is distillation (next page).
- **Control.** An open-weight model (topic 6, Open models and frameworks)
  that you tune and serve yourself keeps your data in-house and changes
  only when you change it.

## What it costs you

You need hundreds to thousands of good examples, a test set the model never
trains on, compute and time. A tuned model is tied to its base: when the
base model retires, you train again on its successor. And the offerings
change. As of December 2026:

- OpenAI closed its self-serve fine-tuning on December 15, 2026. Models
  already tuned keep serving until their base models shut down.
- The Gemini API offers no tunable model, but Google Cloud's Gemini
  Enterprise Agent Platform tunes several Gemini models, with supervised
  tuning and, for some, preference tuning (on pairs of a better and a worse
  reply) or reinforcement tuning (a reward function scores the model's own
  replies).
- Amazon Bedrock fine-tunes models such as Amazon Nova and Meta Llama, and
  offers distillation and reinforcement fine-tuning.
- Open-weight models can be tuned wherever you have GPUs, with libraries
  such as Hugging Face TRL and PEFT, Unsloth or Axolotl, or on hosted
  services such as Together AI.

Check whether, where and for how long your model can be tuned before you
plan around it.

Sources: [Gekhman et al.](https://arxiv.org/abs/2405.05904),
[OpenAI model optimization](https://developers.openai.com/api/docs/guides/model-optimization),
[OpenAI deprecations](https://developers.openai.com/api/docs/deprecations),
[Gemini API tuning](https://aistudio.google.com/docs/model-tuning?generate-content=true),
[Gemini tuning on Google Cloud](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/tuning),
[Amazon Bedrock customization](https://docs.aws.amazon.com/bedrock/latest/userguide/custom-models.html),
[Together AI fine-tuning](https://docs.together.ai/docs/fine-tuning-overview),
[Unsloth](https://unsloth.ai/docs),
[Axolotl](https://docs.axolotl.ai/).
