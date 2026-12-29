# Chunking

Documents are split into chunks before they are embedded, for three
reasons. Embedding models take a limited input, and some cut off the rest
without an error (topic 8, Embeddings and semantic search). A chunk gets
one vector, which can stand for one topic far better than for five. And
the model reads, and you pay for, whatever you retrieve, so smaller
pieces let you send only what matters.

## Size

Too large, and a chunk's vector blurs several topics, so it matches each
of them weakly and brings irrelevant text along. Too small, and a chunk
loses what it needs to make sense: "It is refunded within 14 days" is
useless without the paragraph that says what "it" is.
There is no universal best size. Anthropic's 2024 contextual retrieval
post describes chunks as usually no more than a few hundred tokens, and
as of December 2026 OpenAI's vector stores default to 800 tokens. Start
near there and let your evaluation set decide (page 5); content with
natural units, such as FAQ entries or contract clauses, may suit those
units instead.

## Overlap

Overlap repeats the end of one chunk at the start of the next, so that a
fact near a boundary appears whole in at least one chunk. It costs more
chunks to embed and store, and neighbouring chunks that come back
together repeat each other. Common settings run from none to half a
chunk: as of December 2026, OpenAI's default overlap is 400 of its 800
tokens, the most it allows, and the Gemini API's File Search lets you set
`max_tokens_per_chunk` and `max_overlap_tokens`.

## Structure

Split where the document itself divides, at headings, paragraphs, list
items or functions in code, not every N characters. As of December 2026,
LangChain's recursive splitter, for example, tries to keep paragraphs
whole and drops to smaller units only when one is too long, and it has
splitters that cut Markdown and HTML at their headings. Keep a table with
its header row, or turn each row into a sentence that names its columns.

Store metadata with every chunk: the document's title and URL, the
headings above it, the date it changed and who may see it. You need them
to filter (topic 9, Vector databases), to cite and to prefer fresh
content. Adding the title and headings to the text you embed also helps a
chunk match questions that name its subject:

```python
def text_to_embed(title, headings, chunk):
    """Where the chunk sits in its document, then the chunk."""
    path = " > ".join([title, *headings])
    return f"{path}\n\n{chunk}" if chunk else path
```

## Giving chunks their context

Some techniques give each chunk what the rest of its document says
about it:

- **Contextual retrieval.** Anthropic's method asks a model to write a
  short note, usually 50 to 100 tokens, placing each chunk in its whole
  document, and adds it to the chunk before embedding and before keyword
  (BM25) indexing. In Anthropic's tests, the share of relevant chunks
  missing from the top 20 results fell by 35% with contextual
  embeddings, 49% with contextual BM25 as well, and 67% with reranking
  added. It costs a model call per chunk at indexing time, which prompt
  caching of the document makes cheaper.
- **Late chunking.** Günther et al. (2024) run the whole document through
  a long-context embedding model first, then pool each chunk's token
  vectors into its embedding, so every chunk's vector reflects its
  surroundings without any extra model calls.
- **Small to big.** Index small chunks, which match precisely, but give
  the model the larger section around each match.

This topic's exercise chunks on paragraph boundaries with overlap,
splitting an over-long paragraph between words.

Sources: [Anthropic on contextual retrieval](https://www.anthropic.com/news/contextual-retrieval),
[OpenAI retrieval](https://developers.openai.com/api/docs/guides/retrieval),
[Gemini File Search](https://aistudio.google.com/docs/file-search?generate-content=true),
[LangChain text splitters](https://docs.langchain.com/oss/python/integrations/splitters),
[Günther et al.](https://arxiv.org/abs/2409.04701).
