# Cosine, dot product and normalisation

Searching by meaning needs one number that says how close two vectors are.
Three measures are common, and on the right vectors they agree.

## Dot product and cosine

The **dot product** multiplies two vectors number by number and adds up the
products. It grows when the vectors point the same way, but also when they
are long. A vector's **length**, or norm, is the square root of its dot
product with itself.

**Cosine similarity** divides the dot product by both lengths, which leaves
only the angle between the vectors: 1 when they point the same way, 0 when
they are at right angles, -1 when they point in opposite directions. Length
no longer counts. A zero vector has no direction, so its cosine is
undefined; good code refuses it rather than dividing by zero.

```python
import math


def dot(a, b):
    return sum(x * y for x, y in zip(a, b, strict=True))


def norm(v):
    return math.sqrt(dot(v, v))


def cosine(a, b):
    lengths = norm(a) * norm(b)
    if lengths == 0:
        raise ValueError("a zero vector has no direction")
    return dot(a, b) / lengths


dot([1, 0], [10, 1])     # 10: a long vector scores high
cosine([1, 0], [10, 1])  # 0.995...: only the angle counts
```

## Normalisation

Normalising a vector divides each of its numbers by its length. The result,
a unit vector, points the same way and has length 1. For two unit vectors
both lengths are 1, so their cosine *is* their dot product. That is why
systems often normalise each vector once, when it is stored, and then
compare with a plain dot product, which saves the work of computing lengths
on every comparison.

```python
def normalise(v):
    length = norm(v)
    if length == 0:
        raise ValueError("a zero vector has no direction")
    return [x / length for x in v]
```

The third measure, **Euclidean distance**, the straight-line distance
between the two points, agrees as well. For unit vectors, the squared
distance is exactly 2 minus twice the cosine, so sorting by distance, lowest
first, gives the same order as sorting by cosine, highest first. On
normalised vectors all three measures rank results identically, and you can
use whichever your vector store computes fastest (topic 9, Vector
databases).

## Which models normalise

Check rather than assume, because defaults differ. As of December 2026:

- **OpenAI** and **Voyage AI** return vectors of length 1, and both say a
  dot product gives the cosine.
- **Gemini** models normalise their default 3,072-number vectors.
  gemini-embedding-2 normalises smaller sizes too, but with
  gemini-embedding-001 you must normalise any other size yourself.
- **Sentence Transformers** returns what the model produces unless you pass
  `normalize_embeddings=True`. Some models end with a normalising layer,
  all-MiniLM-L6-v2 among them, and others do not.

A quick test settles it: compute the length of a few vectors. If they all
come out as 1.0, give or take rounding, they are normalised.

A few models are trained for the dot product, so a vector's length carries
information too. The Sentence Transformers docs list some models as "tuned
to be used with the dot-product similarity score". Normalising those throws
the length away, so use the measure the model's documentation names.

## Reading the scores

A cosine of 0.8 does not mean "80% similar". Each model spreads its scores
in its own way: unrelated texts may still score well above 0, and a good
match may beat a poor one by only a few hundredths. Rank by the scores, and
compare them only within one model. When you need a cut-off, such as "no
article is close enough, so say so", choose it from labelled examples for
that model, and choose it again whenever the model changes.

Sources: [OpenAI embeddings FAQ](https://developers.openai.com/api/docs/guides/embeddings),
[Anthropic embeddings (Voyage FAQ)](https://platform.claude.com/docs/en/build-with-claude/embeddings),
[Gemini embeddings](https://aistudio.google.com/docs/embeddings?generate-content=true),
[Sentence Transformers pretrained models](https://sbert.net/docs/sentence_transformer/pretrained_models.html).
