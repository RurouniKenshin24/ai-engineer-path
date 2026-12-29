# The RAG pipeline

A model knows what was in its training data, up to its cutoff, and nothing
about your company's documents. Retrieval-augmented generation, or RAG,
fills the gap at request time: find the passages that bear on the
question, put them in the prompt, and ask the model to answer from them.
Topic 7, Fine-tuning, compared it with prompting and tuning: RAG is the
tool for knowledge that is private, that changes, or that an answer must
cite.

The name comes from Lewis et al. (2020), who paired a pre-trained
sequence-to-sequence model with a neural retriever over a dense vector
index of Wikipedia, then fine-tuned the generator and the retriever's
query encoder together, leaving the document index fixed. Today it covers
any system that retrieves text and hands it to a model, usually with
off-the-shelf models.

## Two halves

**Indexing** runs ahead of time, and again whenever documents change:

1. **Load** pages, files or tickets, and turn PDFs and HTML into text
   that keeps the headings, the tables and each document's title and URL.
2. **Chunk** each document into passages (page 2).
3. **Embed and store** each chunk with its text and metadata: source,
   heading, date, and who may see it. Topic 8, Embeddings and semantic
   search, and topic 9, Vector databases, covered this step.

**Answering** runs on every request:

1. **Retrieve** candidates, often with hybrid search and a permission
   filter, and **rerank** them to a short list (page 3).
2. **Assemble** a prompt from instructions, numbered sources and the
   question (page 4).
3. **Generate**, then **check** the answer: its citations point to real
   sources, or it is the agreed refusal (page 4).

Any step can spoil an answer, which is why page 5 evaluates them one at
a time. In code, the answering half is a short
function whose steps you can swap and test on their own:

```python
REFUSAL = "I can't find that in the documentation."


def answer(question, search, rerank, generate, k=50, n=5):
    """One RAG request: each step is a function passed in."""
    candidates = search(question, k)
    sources = rerank(question, candidates)[:n]
    if not sources:
        return REFUSAL, []  # don't ask the model to guess
    return generate(question, sources), sources
```

## Do you need retrieval?

If everything the model needs fits easily in its context window, you may
not need retrieval at all: send all of it, and cache that unchanging
prefix (topic 1, LLM fundamentals). Anthropic suggested this in 2024 for
knowledge bases under about 200,000 tokens, and Google's long-context
guide likewise invites putting all relevant information up front.
Retrieval pays off when the collection is larger than that, changes often,
needs per-user permissions, or would make every request slow and costly.
And quality tends to fall as a context grows, so a few relevant passages
can beat a whole library.

## Build or buy

Frameworks such as LlamaIndex, LangChain and Haystack (topic 6, Open
models and frameworks) provide each step as a component. Managed services
run the indexing half and retrieval for you. As of December 2026:

- **OpenAI's file search** tool, in the Responses API, searches vector
  stores of uploaded files, which by default cut each file into chunks of
  800 tokens that overlap by 400. Its answers carry file citations.
- **The Gemini API's File Search** chunks, embeds and indexes files in a
  file search store, and reports the chunks it used as grounding
  metadata.
- **Amazon Bedrock Knowledge Bases** connect to data sources, retrieve
  with optional reranking, and can return citations with the answer.

A managed service is the quickest start, but you may not be able to
choose its chunking or embedding model, or see why a passage came back.
The rest of this topic is what you need to judge one, or build your own.

Sources: [Lewis et al.](https://arxiv.org/abs/2005.11401),
[Anthropic on contextual retrieval](https://www.anthropic.com/news/contextual-retrieval),
[Gemini long context](https://aistudio.google.com/docs/long-context?generate-content=true),
[OpenAI file search](https://developers.openai.com/api/docs/guides/tools-file-search),
[OpenAI retrieval](https://developers.openai.com/api/docs/guides/retrieval),
[Gemini File Search](https://aistudio.google.com/docs/file-search?generate-content=true),
[Amazon Bedrock Knowledge Bases](https://docs.aws.amazon.com/bedrock/latest/userguide/knowledge-base.html).
