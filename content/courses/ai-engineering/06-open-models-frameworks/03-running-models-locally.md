# Running models locally

Running a model yourself turns a price per token into questions of memory
and speed, and a little arithmetic answers both.

## Memory

The weights come first. At 16-bit precision (BF16 or FP16) each parameter
takes 2 bytes, so an 8-billion-parameter model needs about 16 GB before
it reads a single token. Quantization stores the weights in fewer bits:
8 bits halves that, and a common 4-bit format, at about 4.5 bits per
weight once its scaling factors are counted, brings it under 5 GB.
Quality usually drops little at 8 bits and more as the bits go down, by an
amount that depends on the model and the task, so measure it on your own
cases.

Then the KV cache: the keys and values the model keeps for every token of
the context, in every layer, so that it needn't recompute them. It grows
with the context length and with the number of requests served at once,
and a long context can need more memory than the weights.

```python
def weights_gb(params_billion, bits_per_weight):
    """Memory for the weights alone."""
    return params_billion * bits_per_weight / 8


def kv_cache_gb(layers, kv_heads, head_dim, tokens, bytes_each=2):
    """Keys and values for one sequence, at 16-bit precision."""
    return 2 * layers * kv_heads * head_dim * tokens * bytes_each / 1e9


# Qwen3-8B's published config: 36 layers, 8 KV heads of 128 dims
print(weights_gb(8.2, 16), weights_gb(8.2, 4.5))  # 16.4 and about 4.6
print(kv_cache_gb(36, 8, 128, 32_768))  # about 4.8
```

The runtime needs some working memory on top. A mixture-of-experts model
must hold all its weights but reads only a few experts for each token:
OpenAI's gpt-oss-120b has 117 billion parameters, 5.1 billion of them
active per token, and with its weights in a 4-bit format (MXFP4) it runs
on a single 80 GB GPU.

## Speed

Serving one request at a time, each new token means reading every active
weight from memory, so memory bandwidth sets a rough ceiling: tokens per
second can't beat the bandwidth divided by the bytes read per token,
unless a trick such as speculative decoding (topic 1, LLM fundamentals)
checks several drafted tokens in one read of the weights. With made-up
round numbers, 100 GB/s and 5 GB of weights allow at most about 20 tokens
a second, which is why a quantized model is often faster as well as
smaller. Reading the prompt, the prefill, handles many tokens in one pass
and is limited by compute instead. Servers raise total throughput by
batching many users' requests, so that the weights are read once for all
of them.

## Runtimes

As of December 2026, a few tools cover most needs:

- **On one machine:** llama.cpp runs GGUF model files on CPUs and GPUs,
  Apple silicon included. Ollama and LM Studio download and run models
  with little setup, and MLX LM runs them on Apple silicon.
- **Serving many users:** vLLM and SGLang are built for throughput. vLLM,
  for example, batches requests continuously and stores the KV cache in
  pages, so little memory goes to waste. Hugging Face's own server, TGI,
  is now in maintenance mode and recommends them.

Most of these expose an OpenAI-compatible endpoint, so the client from
topic 2, Calling LLM APIs, talks to a local model once you change its base
URL.

## The trade-offs

- **Privacy and control:** prompts stay on your machines, and the model
  changes only when you change it.
- **Cost:** no bill per token, but hardware, power and people's time. A
  GPU you keep busy can beat API prices; one that sits idle rarely does.
- **Quality:** a model small enough for a laptop is usually well behind
  the best hosted ones on hard reasoning, though often good enough for
  extraction, classification and short rewrites.
- **Operations:** uptime, scaling, monitoring and upgrades are yours.
- **Chat templates:** each model expects its own format for messages.
  Runtimes read it from the model's files, and the Transformers docs warn
  that the wrong control tokens make answers drastically worse.

Sources: [Optimizing LLMs in production](https://huggingface.co/blog/optimize-llm),
[GGUF on the Hub](https://huggingface.co/docs/hub/gguf),
[Qwen3-8B](https://huggingface.co/Qwen/Qwen3-8B),
[gpt-oss](https://openai.com/index/introducing-gpt-oss/),
[llama.cpp](https://github.com/ggml-org/llama.cpp),
[Ollama](https://docs.ollama.com/),
[LM Studio](https://lmstudio.ai/docs/app),
[MLX LM](https://github.com/ml-explore/mlx-lm),
[vLLM](https://docs.vllm.ai/en/latest/),
[SGLang](https://docs.sglang.io/),
[TGI](https://huggingface.co/docs/text-generation-inference/index),
[chat templates](https://huggingface.co/docs/transformers/chat_templating).
