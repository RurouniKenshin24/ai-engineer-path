# LoRA and PEFT

## Why full fine-tuning is heavy

Full fine-tuning updates every weight. Training then holds in memory the
weights, a gradient for each, and the optimizer's state, which for the
common Adam optimizer is two more numbers per weight, plus the activations
of the current batch. The LoRA paper gives an extreme case: fine-tuning
all of GPT-3's 175 billion parameters took 1.2 TB of GPU memory, and every
tuned copy was a 350 GB checkpoint.

Parameter-efficient fine-tuning (PEFT) cuts much of this. It freezes the
pretrained weights and trains a small number of extra or selected
parameters, so only those need gradients and optimizer state, and the
result is a small file. The frozen weights must still fit in memory, which
you can estimate as in topic 6, Open models and frameworks. Hugging Face's
PEFT library implements LoRA and many other methods.

## How LoRA works

LoRA, low-rank adaptation (Hu et al., 2021), assumes the change a task
needs in a weight matrix can be described with far fewer numbers than the
matrix holds. For a frozen matrix W of d rows and k columns, it trains two
thin matrices, B with d rows and r columns and A with r rows and k columns,
where the rank r is small, such as 8 or 16. The layer then computes Wx +
BAx, the update scaled by a factor alpha / r. B starts at zero, so
training begins from the unchanged model.

```python
def lora_params(d, k, r):
    """Trainable parameters LoRA adds to one d x k weight matrix."""
    return r * (d + k)


full = 4096 * 4096          # 16,777,216 weights in the matrix
lora_params(4096, 4096, 8)  # 65,536, about 0.4% of them
```

On GPT-3 the paper cut the trainable parameters about 10,000 times and
training memory to 350 GB. Adapting just two of the attention matrices at
rank 4 shrank the checkpoint from 350 GB to about 35 MB. On the two tasks
where it compared ranks, 1 or 2 was enough, though the authors warn that
a small rank won't suit every task. Quality matched or beat full
fine-tuning on the models it tested.

## Serving adapters

After training you can merge the update into the weights, W plus the
scaled BA, and serve an ordinary model with no extra latency. Or keep
adapters separate: one base model in memory, a small adapter per task or
customer, swapped or, with suitable serving software, mixed within a
batch. PEFT can do both.

## In practice

With Hugging Face libraries, LoRA is a configuration passed to the
trainer (version-specific; checked against PEFT 0.22 and TRL 1.20 in
December 2026):

```python
from peft import LoraConfig

config = LoraConfig(
    r=16,                         # the rank
    lora_alpha=32,                # scales the update by 32 / 16
    target_modules="all-linear",  # every linear layer but the output
    task_type="CAUSAL_LM",
)
# SFTTrainer(model=..., train_dataset=..., peft_config=config)
```

TRL's guide suggests a higher learning rate for adapters, around 1e-4,
than for full fine-tuning. Hosted services expose fewer settings. As of
December 2026, Gemini tuning on Google Cloud takes an adapter size (1, 2,
4, 8 or 16, depending on the model), a number of epochs and a multiplier
on its recommended learning rate, while Together AI lets you set the LoRA
rank, alpha and target modules.

QLoRA (Dettmers et al., 2023) goes further: it quantizes the frozen base
model to 4 bits (topic 6) and trains LoRA adapters on top, which let its
authors fine-tune a 65-billion-parameter model on one 48 GB GPU while
matching 16-bit fine-tuning on their tasks.

LoRA is not free quality. Biderman et al. (2024) found that at the usual
low ranks it learned code and maths substantially less well than full
fine-tuning, but kept more of the base model's skills outside the target
domain. It is usually the first thing to try for style, format and
narrow tasks; for a large new domain, compare it with full fine-tuning.

Sources: [Hu et al.](https://arxiv.org/abs/2106.09685),
[PEFT](https://huggingface.co/docs/peft/index),
[PEFT LoRA guide](https://huggingface.co/docs/peft/developer_guides/lora),
[TRL SFT Trainer](https://huggingface.co/docs/trl/sft_trainer),
[Gemini tuning settings](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-use-supervised-tuning),
[Together AI LoRA](https://docs.together.ai/docs/lora-training-and-inference),
[Dettmers et al.](https://arxiv.org/abs/2305.14314),
[Biderman et al.](https://arxiv.org/abs/2405.09673),
[Gemini supervised tuning](https://docs.cloud.google.com/gemini-enterprise-agent-platform/models/gemini-supervised-tuning).
