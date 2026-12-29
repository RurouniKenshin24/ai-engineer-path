# Why a vector database

Topic 8, Embeddings and semantic search, ranked a query against every
stored vector. That exact search is simple and never misses, and with a
numerical library it stays fast enough up to perhaps a few hundred
thousand vectors. Past that, the arithmetic catches up with it.

## What exact search costs

Every query reads every vector and does one multiply-add per number:

```python
def exact_search_cost(count, dims, bytes_per_number=4):
    """Multiply-adds and gigabytes read for one brute-force query."""
    multiply_adds = count * dims
    gigabytes = count * dims * bytes_per_number / 1e9
    return multiply_adds, gigabytes


print(exact_search_cost(10_000_000, 1536))  # (15360000000, 61.44)
```

For ten million vectors of 1,536 numbers, that is about 15 billion
multiply-adds and 61 GB read for every query. At a made-up round 100 GB/s of
memory bandwidth, on a machine holding all 61 GB in memory, one query takes
over half a second.

## What a vector database adds

An approximate nearest neighbour (ANN) index, the subject of page 2, finds
most of the true top k while reading a small fraction of the vectors. A
vector database wraps such an index in what an application needs around
it:

- **Records, not bare vectors.** Each entry has an id, the vector, and
  metadata such as its source, language, owner or date, often with the
  text itself, so one query returns enough to show or cite a result.
- **Filters.** "The five best matches among this customer's English
  documents from 2024" (page 4).
- **Writes while serving.** Upserts and deletes take effect while queries
  keep running (page 5).
- **Isolation.** Namespaces or tenants keep one customer's data out of
  another's results (page 4).
- **Operations.** Persistence, replication, backups, access control and
  monitoring, and often keyword or hybrid search (topic 8) in the same
  query.

A library such as FAISS or hnswlib gives you the index alone, inside your
own process: you add vectors under integer ids and search them. For a
batch job or a prototype that may be all you need, but everything else on
the list is then yours to build.

## Three places to run one

As of December 2026, a few examples among many:

- **A vector database service.** Pinecone is sold as a managed service,
  and Qdrant, Weaviate and Milvus can be rented that way or run yourself.
  You get scale and features built for vectors, and one more system that
  must be kept in step with your source of truth.
- **Vector search in a database you already run.** pgvector adds vector
  columns and indexes to PostgreSQL, and search engines such as
  Elasticsearch and OpenSearch index vectors too. Vectors then share
  transactions, joins, backups and permissions with the rest of your data,
  which removes a whole class of sync bugs.
- **Embedded in your process.** FAISS, Chroma, LanceDB and sqlite-vec run
  inside your application and keep data in memory or in local files: good
  for notebooks, tests, desktop and on-device apps, and small services.

## Choosing

Start from numbers, not products: how many vectors, how often they change,
how many queries a second, the latency you need, and how many tenants. Below
a few hundred thousand vectors, exact search, or the database you already
run, is often enough. If you already run PostgreSQL, pgvector is a sound
default until measurements say otherwise. A dedicated service earns its
place when scale, tenancy or write volume outgrow that, or when nobody on
the team wants to run the infrastructure. In an interview, state those
numbers before you name a product.

Whichever you choose, each index serves one distance measure: use the one
your embedding model calls for (topic 8). pgvector, for example, needs an
index per distance function, and for unit vectors its docs recommend inner
product, which ranks them as cosine does, for speed.

Sources: [FAISS](https://github.com/facebookresearch/faiss),
[hnswlib](https://github.com/nmslib/hnswlib),
[Pinecone](https://docs.pinecone.io/),
[Qdrant](https://qdrant.tech/documentation/),
[Weaviate](https://docs.weaviate.io/weaviate),
[Milvus](https://milvus.io/docs),
[pgvector](https://github.com/pgvector/pgvector),
[Elasticsearch kNN search](https://www.elastic.co/docs/solutions/search/vector/knn),
[OpenSearch vector search](https://docs.opensearch.org/latest/vector-search/),
[Chroma](https://docs.trychroma.com/),
[LanceDB](https://docs.lancedb.com/),
[sqlite-vec](https://github.com/asg017/sqlite-vec).
