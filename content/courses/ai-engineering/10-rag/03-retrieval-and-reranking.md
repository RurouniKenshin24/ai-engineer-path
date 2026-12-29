# Retrieval and reranking

Retrieval in RAG is the search of topic 8, Embeddings and semantic search,
and topic 9, Vector databases, tuned for one job: getting the passages
that answer the question onto a short list.

## Candidates

- **Search both ways.** Hybrid search (topic 8) usually helps, because
  questions often hinge on an exact name or code that embeddings blur;
  measure it on your collection.
- **Filter in the query.** Restrict the search to what this user may see,
  and to the right product or version, inside the search itself, as
  topic 9 showed for tenants. A passage the user may not read must never
  reach the prompt; OWASP's 2025 top ten risks for LLM apps include weak
  access control in vector stores.
- **Fetch more than you send.** Take 50 to 150 candidates, more than the
  prompt will hold, so that a reranker has something to choose from, and
  tune the index's search width, such as `ef_search` (topic 9), for recall
  at that depth.

## Better queries

Users write short, vague questions, and follow-ups such as "and for annual
plans?" mean nothing on their own. A small model can help before search:

- **Rewrite** a follow-up into a standalone query, using the conversation:
  "refund policy for annual plans".
- **Expand** one question into several phrasings, search with each, and
  merge the results with rank fusion.
- **Imagine an answer.** HyDE (Gao et al., 2022) asks a model to write a
  hypothetical answer and searches with its embedding, since an answer
  looks more like the documents than a question does. Its invented
  details never reach the answer, because only real documents come back,
  though a wrong guess can steer the search.

Each adds a model call, and its latency, to every request: keep it only if
your evaluation shows a gain.

## Reranking

An embedding model is a bi-encoder: it embeds the query and each passage
separately, so the passages can be embedded ahead of time. A cross-encoder
reads the query and one passage together and returns a relevance score.
It judges relevance better, but runs once per pair at query time, so it
can't search a whole collection. The usual answer is two stages, as the
Sentence Transformers docs describe: a fast search returns, say, 100
candidates, and a cross-encoder reorders them. This is a second model,
not topic 9's rescoring with the original vectors.

```python
def rerank(query, candidates, score, top_n=5, min_score=None):
    """Return the best top_n (chunk_id, text) pairs, best first.

    score(query, text) is the reranker. Ties go to the smaller id;
    candidates scoring under min_score are dropped.
    """
    scored = sorted(
        (-score(query, text), cid, text) for cid, text in candidates
    )
    return [
        (cid, text)
        for neg, cid, text in scored[:top_n]
        if min_score is None or -neg >= min_score
    ]
```

The options, as of December 2026: open cross-encoder models run with a
library such as Sentence Transformers; hosted rerank APIs, such as
Cohere's Rerank 5 models, Voyage AI's rerank-3 and Google Cloud's ranking
API, all of which take a query and a list of documents and return them
scored and sorted; or a chat model asked to judge relevance, which is
flexible but slower and dearer. A reranker's score also makes a better
"nothing relevant" cut-off than raw vector similarity (page 4), though,
like topic 8's similarity cut-off, it must be tuned on labelled examples.

## How many to send

More passages raise the chance that the answer is among them, but add
noise, cost and latency. Liu et al. (2023) gave two models of the time,
GPT-3.5 Turbo and Claude 1.3, 50 retrieved documents instead of 20, and
their accuracy rose by only about 1.5% and 1%: they made poor use of the
extra context.
Anthropic's 2024 tests, by contrast, found 20 chunks better than 5 or
10. The right number depends on your models and data, so measure it
(page 5).

Sources: [OWASP vector and embedding weaknesses](https://genai.owasp.org/llmrisk/llm082025-vector-and-embedding-weaknesses/),
[Gao et al.](https://arxiv.org/abs/2212.10496),
[Sentence Transformers retrieve and re-rank](https://www.sbert.net/examples/cross_encoder/applications/README.html),
[Cohere Rerank](https://docs.cohere.com/docs/rerank),
[Voyage AI rerankers](https://docs.voyageai.com/docs/reranker),
[Google Cloud ranking API](https://docs.cloud.google.com/generative-ai-app-builder/docs/ranking),
[Liu et al.](https://arxiv.org/abs/2307.03172),
[Anthropic on contextual retrieval](https://www.anthropic.com/news/contextual-retrieval).
