# Upserts and deletes

Documents change, and a vector store has to follow them without
duplicates, ghosts or stale answers. Most bugs here are in the ingestion
code, not in the database.

## Upserts need stable ids

An upsert inserts a record, or replaces the record that has the same id.
Re-running ingestion is safe only if each chunk gets the same id every
time, so derive it from the document and the chunk's position, such as
`handbook:3`. With random ids, every run adds another copy. Some stores
accept only integers or UUIDs as ids, Qdrant among them as of December
2026; `uuid.uuid5` turns a string into a UUID that is the same every
time.

In many stores, Pinecone and Qdrant among them as of December 2026, an
upsert replaces the whole record, metadata included, and a separate call
changes single fields. Store a hash of each chunk's text in its metadata,
too, and skip chunks whose hash hasn't changed: embedding them again costs
money and changes nothing.

## Shrinking documents leave ghosts

If a document had 12 chunks and now has 9, upserting the new 9 leaves the
old chunks 9 to 11 behind, still searchable and still cited in answers.
Delete whatever the new version doesn't contain, by id or with a filter
on the document's id. In PostgreSQL with pgvector, both steps fit in one
transaction, so no query ever sees half a document:

```python
# psycopg 3 with pgvector-python 0.5, as of December 2026, and a table
# chunks (id text PRIMARY KEY, doc_id text, body text,
# embedding vector(1536)), a fixed size so that pgvector can index it
from pgvector import Vector

UPSERT = """
    INSERT INTO chunks (id, doc_id, body, embedding)
    VALUES (%s, %s, %s, %s)
    ON CONFLICT (id) DO UPDATE
    SET body = EXCLUDED.body, embedding = EXCLUDED.embedding
"""
STALE = "DELETE FROM chunks WHERE doc_id = %s AND id <> ALL(%s::text[])"


def replace_document(conn, doc_id, chunks):
    """Store a document's new (text, vector) chunks; [] removes it.

    conn is a psycopg connection after pgvector's register_vector(conn).
    """
    ids = [f"{doc_id}:{n}" for n in range(len(chunks))]
    with conn.transaction():
        for chunk_id, (text, vector) in zip(ids, chunks, strict=True):
            conn.execute(UPSERT, (chunk_id, doc_id, text, Vector(vector)))
        conn.execute(STALE, (doc_id, ids))
```

With an empty list, `id <> ALL` holds for every row, so all of the
document's chunks go.

## Deletes take time to disappear

- **Visibility.** Many distributed stores are eventually consistent: a
  write is acknowledged before every query can see it. As of December
  2026, Pinecone's docs warn of a slight delay and offer sequence numbers
  to check whether a write has been indexed. PostgreSQL shows a committed
  change to every later query on the same server, though read replicas can
  lag. A test or a pipeline that writes and then reads at once must allow
  for this.
- **Space.** Inside an index, a deleted record is often only marked and
  skipped at first, and still takes space and time until a later compaction
  or vacuum removes it. For HNSW (page 2), as of December 2026, hnswlib
  marks deleted nodes and skips them, pgvector removes them when PostgreSQL
  vacuums, and FAISS's HNSW index can't remove vectors at all.
- **Every copy.** A deletion for privacy or legal reasons must reach
  replicas, backups, caches and exports, and the text stored beside the
  vector. As topic 8, Embeddings and semantic search, showed, a vector can
  be turned back into much of its text, so treat vectors as personal data
  too.

## Changing the embedding model

A new model almost always means new vectors for everything (topic 8). Build
a second index or collection and fill it while the old one keeps serving,
write new documents to both, and compare recall on your test queries (page
3). Then switch reads over, and drop the old index only once you are sure.
Some stores make the switch a single atomic step: a Qdrant alias, for
example, can be moved from the old collection to the new one without
interrupting queries.

Topic 10, RAG, builds on all of this: chunking documents, retrieving them
with these filters and putting them in front of a model.

Sources: [pgvector](https://github.com/pgvector/pgvector),
[pgvector-python](https://github.com/pgvector/pgvector-python),
[PostgreSQL INSERT ... ON CONFLICT](https://www.postgresql.org/docs/current/sql-insert.html),
[Python uuid](https://docs.python.org/3/library/uuid.html),
[hnswlib](https://github.com/nmslib/hnswlib),
[FAISS indexes](https://github.com/facebookresearch/faiss/wiki/Faiss-indexes),
[Qdrant points](https://qdrant.tech/documentation/concepts/points/),
[Pinecone upserts](https://docs.pinecone.io/guides/index-data/upsert-data),
[Pinecone data freshness](https://docs.pinecone.io/guides/index-data/check-data-freshness),
[Qdrant aliases](https://qdrant.tech/documentation/concepts/collections/).
