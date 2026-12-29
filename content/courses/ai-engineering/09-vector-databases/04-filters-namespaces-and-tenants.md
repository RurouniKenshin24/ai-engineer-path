# Filters, namespaces and tenants

Real queries carry conditions: only this customer's documents, only
English, only the last two years. How a store combines a condition with an
approximate index decides whether you get k results, the right ones, and
fast.

## Three ways to filter

- **Post-filtering:** take the index's top candidates, then drop those that
  fail. It is simple, and breaks on selective filters. pgvector's docs gave
  the example of a condition that matches 10% of rows: HNSW with its default
  `ef_search` of 40 then returns about 4 rows on average. Fetching more
  candidates helps, but guarantees nothing. pgvector's iterative index
  scans, added in 0.8.0 and on by default for HNSW since 1.0, keep scanning
  and filtering until enough rows pass or a limit is reached (20,000 tuples
  by default).
- **Pre-filtering:** find every record that passes first, with an ordinary
  index on the metadata, then search only those, exactly: complete and fast
  when few records pass, but a brute-force search of most of the collection
  when most do.
- **Filtering during the search:** the index walk skips records that fail
  and keeps going until it has k that pass. Weaviate builds an allow list
  of the passing records first, which its docs call pre-filtering, then
  walks the graph with it, by default since version 1.34 with its version
  of ACORN (Patel and others, 2024).

Good stores adapt to how selective the filter is. As of December 2026,
Qdrant, for example, scans the matching points exactly when its estimate
says few match, and otherwise walks a graph with extra links for the
indexed fields, which keep it connected under the filter. Whatever the
store, index the fields you filter on, and measure recall with your real
filters.

## Namespaces and tenants

An app that serves many customers, or tenants, must keep their data
apart. Three common designs, from most to least isolated, with each
product's advice as of December 2026:

- **An index or collection per tenant.** The strongest isolation, and
  removing a tenant drops one object, but each carries fixed overhead.
  Qdrant's docs advise it only for a limited number of tenants that need
  strict isolation.
- **A namespace or partition per tenant inside one index.** Each query
  targets one namespace and can't see the others. Pinecone recommends a
  namespace per tenant and stores each separately; Weaviate keeps each
  tenant on its own shard; Milvus's partition key routes millions of
  tenants into a fixed set of partitions, which shares storage and
  isolates less.
- **One shared index with a tenant field.** Every query filters on the
  tenant's id. It is the cheapest design and suits many small tenants,
  but isolation is only as good as that filter. Qdrant recommends it,
  with the field marked as a tenant index so each tenant's records are
  stored together.

## The filter is a security boundary

In a shared index, a forgotten tenant filter leaks one customer's data to
another. As topic 5, Multimodal input, did for file IDs, take the tenant
from the authenticated session on the server, never from the request body
or a model's tool call (topic 4, Structured output and tool use), and add
it in the one function every query passes through:

```python
def search_for(user, store, vector, k, filter=None):
    """Scope every query to the caller's tenant, set by the server."""
    scoped = dict(filter or {})
    if "tenant" in scoped:
        raise ValueError("the tenant comes from the session")
    scoped["tenant"] = user.tenant_id
    return store.query(vector, k, filter=scoped)
```

Let the store enforce it too where it can. Since version 1.21, Qdrant
can reject reads that don't filter on the tenant field, and PostgreSQL's
row-level security can make the database hide other tenants' rows from
ordinary queries. Check, too, how your store treats a record without a
field: in some, a negative filter such as "not private" matches records that
never said, which this topic's exercise forbids.

Sources: [pgvector 0.8.7 filtering](https://github.com/pgvector/pgvector/tree/v0.8.7#filtering),
[pgvector 1.0 notes](https://github.com/pgvector/pgvector#10),
[Qdrant filtering](https://qdrant.tech/documentation/search-design/vector-search-filtering/),
[Weaviate filtering](https://docs.weaviate.io/weaviate/concepts/filtering),
[ACORN](https://arxiv.org/abs/2403.04871),
[Qdrant multitenancy](https://qdrant.tech/documentation/manage-data/multitenancy/),
[Pinecone multitenancy](https://docs.pinecone.io/guides/index-data/implement-multitenancy),
[Weaviate multi-tenancy](https://docs.weaviate.io/weaviate/manage-collections/multi-tenancy),
[Milvus multi-tenancy](https://milvus.io/docs/multi_tenancy.md),
[PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).
