# Dimensions

An embedding's dimension is how many numbers it holds, which is not its
length in the sense of page 2. Every model has a default, and some let you
choose. More numbers can keep finer distinctions, but each one costs
storage, memory and time on every search.

## What size costs

A 32-bit float takes 4 bytes, so raw storage is simple arithmetic:

```python
def storage_bytes(count, dims, bytes_per_number=4):
    """Raw vector storage, before any index overhead."""
    return count * dims * bytes_per_number


storage_bytes(1_000_000, 1536) / 1e9  # 6.144 GB
storage_bytes(1_000_000, 256) / 1e9   # 1.024 GB
```

Comparison time grows the same way: a dot product over 3,072 numbers does
four times the work of one over 768. Indexes add memory of their own on top
(topic 9, Vector databases), and many keep the vectors in memory for
speed, so the dimension shows up on the hosting bill for as long as the
collection exists.

## Typical sizes

As of December 2026:

- **OpenAI:** text-embedding-3-small returns 1,536 numbers and
  text-embedding-3-large 3,072. The `dimensions` parameter asks for fewer.
- **Gemini:** gemini-embedding-2 and gemini-embedding-001 return 3,072 by
  default. `output_dimensionality` takes 128 to 3,072, and the docs
  recommend 768, 1,536 or 3,072.
- **Voyage AI:** voyage-4, voyage-4-large and voyage-4-lite return 1,024
  by default, or 256, 512 or 2,048 through `output_dimension`.
- **Open models:** all-MiniLM-L6-v2, small enough for a laptop, returns
  384.

## Shortening a vector

How can a model offer several sizes from one vector? Typically, it is
trained so that the first numbers carry the most information, and the first
256 numbers of a 1,024-number vector make a usable embedding on their own.
The technique is Matryoshka representation learning (Kusupati et al., 2022),
and Google's and Voyage's docs name it. The loss can be small: OpenAI
reports that text-embedding-3-large cut to 256 numbers still beats its older
text-embedding-ada-002 at its full 1,536 on the MTEB benchmark.

Asking the API for the size you want is simplest. If you shorten stored
vectors yourself, two rules apply:

- **Only for models trained this way.** The first 256 numbers of an
  ordinary embedding are no more important than the rest.
- **Normalise again.** Cutting a unit vector makes it shorter than 1, so
  its dot products are no longer cosines. OpenAI's and Voyage's docs both
  say to normalise after shortening.

```python
import math


def shorten(v, dims):
    """Keep the first dims numbers, then scale back to length 1."""
    if not 0 < dims <= len(v):
        raise ValueError(f"dims must be from 1 to {len(v)}")
    head = v[:dims]
    length = math.hypot(*head)
    if length == 0:
        raise ValueError("the shortened vector is all zeros")
    return [x / length for x in head]
```

## Fewer bits per number

Quantization, which topic 6, Open models and frameworks, applied to model
weights, works on vectors too: each number takes fewer bits. 8-bit integers
are 4 times smaller than 32-bit floats, and one bit per number is 32 times
smaller. As of December 2026, Voyage's API returns either form for its
supported models, and Sentence Transformers can quantize the output of open
models. Its docs report that searching with 1-bit vectors, then rescoring
the best candidates by comparing the full-precision query vector with their
1-bit vectors, kept up to about 96% of retrieval performance. Topic 9
returns to this on the index side.

## Choosing a model and a size

Benchmarks are a starting point. The MTEB leaderboard on Hugging Face
compares models across tasks such as retrieval, classification and
clustering, and when the benchmark appeared in 2022 its authors found no
single model best at every task. Your own data decides, though. Write 30 to
50 real queries, each with the documents that should answer it, embed your
collection with two or three candidate models and sizes, and measure what
share of the right documents reach the top five for each query, which is
called recall@5 (topic 10, RAG). Then pick the smallest model and size
that keeps the recall you need: smaller vectors are cheaper for the whole
life of the index, and changing model later means embedding everything
again.

Sources: [OpenAI embeddings](https://developers.openai.com/api/docs/guides/embeddings),
[Gemini embeddings](https://aistudio.google.com/docs/embeddings?generate-content=true),
[Voyage embeddings](https://docs.voyageai.com/docs/embeddings),
[Matryoshka representation learning](https://arxiv.org/abs/2205.13147),
[Sentence Transformers quantization](https://sbert.net/examples/sentence_transformer/applications/embedding-quantization/README.html),
[MTEB paper](https://arxiv.org/abs/2210.07316),
[MTEB leaderboard](https://huggingface.co/spaces/mteb/leaderboard).
