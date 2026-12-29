# Evaluating RAG and common failures

A wrong answer can come from retrieval, which never found the passage, or
from generation, which had the passage and misused it. Evaluate the two
halves separately, so that you know which one to fix.

## An evaluation set

Start with 20 to 50 real questions, from logs or written to look like
them. For each, record the documents or chunks that answer it and the key
facts a good answer contains. Include questions the documents can't
answer, with "none" as their source. Label by document or section rather
than by chunk id, if you can, so that the labels survive a change of
chunking.

## Retrieval

Measure retrieval on the list that actually reaches the prompt, after
reranking:

- **Recall@k:** of the relevant chunks or pages, the share in the top k
  (topic 8, Embeddings and semantic search).
- **Hit rate@k:** the share of questions with at least one relevant result
  in the top k.
- **MRR**, mean reciprocal rank: the average of 1 / rank of the first
  relevant result, counting 0 when there is none, which rewards putting
  it first.

```python
def to_pages(chunk_ids, page_of):
    """Ranked chunk ids to ranked page ids, each page once, at its best."""
    return list(dict.fromkeys(page_of[c] for c in chunk_ids))


def retrieval_scores(cases, retrieve, k=5):
    """Mean recall@k and MRR over (question, relevant_ids) cases.

    relevant_ids are the ids you labelled: chunk ids, or page ids if
    retrieve maps its chunks with to_pages, so that k counts pages.
    Cases with none, the unanswerable ones, are skipped.
    """
    scored = [(q, set(rel)) for q, rel in cases if rel]
    if not scored:
        return 0.0, 0.0
    recall = mrr = 0.0
    for question, relevant in scored:
        top = retrieve(question)[:k]
        recall += len(relevant & set(top)) / len(relevant)
        ranks = [i for i, d in enumerate(top, 1) if d in relevant]
        mrr += 1 / ranks[0] if ranks else 0.0
    return recall / len(scored), mrr / len(scored)
```

## Generation

- **Faithfulness**, or groundedness: are the answer's claims supported by
  the sources it was given? As of December 2026, Ragas, for example,
  scores it as the share of claims the retrieved context supports. A
  faithful answer can still be wrong if the sources were wrong, and a
  correct one can be unfaithful if it came from the model's memory.
- **Correctness:** does it answer the question, with the key facts?
- **Citations:** does each cited source support the claim beside it?
- **Refusals:** does it refuse the unanswerable questions, and only them?

Code can check that citations point to real sources, and spot the
refusal sentence. Judging support and correctness usually needs a
grading model with a rubric, checked against your own labels first;
libraries such as Ragas and DeepEval package such metrics. Topic 14,
Evals and LLMOps, goes deeper.

## Common failures

Barnett et al. (2024) list seven failure points, drawn from three case
studies of RAG systems. Mapped onto the pipeline:

- **Missing content:** the answer isn't in the documents, and the system
  answers anyway. Refuse, and log the gap.
- **Missed the top ranks:** the passage exists but ranks below the cut.
  Try hybrid search, reranking, query rewriting or different chunks.
- **Not in context:** it was retrieved but dropped while the prompt was
  assembled, for example by the token budget.
- **Not extracted:** it was in the prompt, but noise or contradicting
  passages hid it. Send fewer, better passages.
- **Wrong format, wrong level of detail, or incomplete** answers, which
  usually point to the prompt or the model rather than to retrieval.

Others come from the data around the pipeline: stale chunks of an old
version still in the index (topic 9, Vector databases), two documents
that disagree, a table split from its header, a passage the user should
never have seen, and text planted to steer the model. Barnett et al.
conclude that a RAG system can only be fully validated in operation, so
log each question, the chunks retrieved and the answer, and turn every
failure into a new case.

This topic's project builds a question-answering bot over a docs site,
with citations and a 20-question evaluation set.

Sources: [Ragas faithfulness](https://docs.ragas.io/en/stable/concepts/metrics/available_metrics/faithfulness/),
[DeepEval](https://github.com/confident-ai/deepeval),
[Barnett et al.](https://arxiv.org/abs/2401.05856).
