# Mini vector store

Your team's help-centre search keeps its article vectors in a Python dict and ranks all of them
for every query. Now it has to serve several customers, each with its own articles, and to
search only English articles from the last few years when asked. Articles also change: an edited
article must replace its old version, and a removed one must stop showing up. Before you choose
a vector database, you write a small one in memory, to learn the contract most vector databases
offer: upsert, delete, namespaces, metadata filters and top-k queries.

Real vector databases usually answer queries with approximate indexes such as HNSW. Yours
searches exactly, by comparing the query with every record. That is no loss here: an exact
search is what you measure an approximate index's recall against, and a store with the same
interface makes a good fake in your tests.

## Task

The starter gives you `Match(id, score, metadata)`, a named tuple; use it as it is.

Write the class `VectorStore`. `VectorStore(dimension)` holds vectors of exactly `dimension`
numbers, like a vector column or an index created for one embedding model. `dimension` must be
an `int` of 1 or more; anything else raises `ValueError`.

A record is an id, a vector and a dict of metadata, and it lives in a namespace. These rules hold
in every method:

- A vector is a list or tuple of numbers (`int` or `float`). Every vector given to `upsert` or
  `query` must have exactly `dimension` numbers and must not be all zeros, which has no
  direction. Otherwise raise `ValueError`.
- ids and namespaces are non-empty strings; anything else raises `ValueError`.
- A call that raises changes nothing.

Write `upsert(id, vector, metadata, namespace="default")`. It inserts the record, or replaces it
if the namespace already has a record with that id, and returns `True` if the id was new there
and `False` if a record was replaced.

- Replacing keeps nothing of the old record: its vector and every old metadata field are gone.
  Many vector databases behave this way (Pinecone's and Qdrant's upserts, for example, as of
  December 2026), so changing one field means sending the whole record again or using a
  separate update call.
- Keep your own copies of `vector` and `metadata`, so that a caller who changes their list or
  dict afterwards doesn't change the record.

Write `delete(id, namespace="default")`. It removes the record and returns `True`, or returns
`False` if there was no such record in that namespace. Deleting a missing id is not an error, so
a delete can safely be retried. Only the given namespace is touched.

Write `count(namespace="default")`. It returns the number of records in the namespace, 0 for a
namespace that holds none.

Namespaces never see each other's records. The same id may exist in several namespaces, as two
separate records, and `"default"` is a namespace like any other.

Write `query(vector, k, filter=None, namespace="default")`. It returns a list of at most `k`
`Match` values, the records in the namespace that pass the filter and are closest to `vector`.

- `k` must be 1 or more, and `vector` must be valid: raise `ValueError` otherwise, even when the
  namespace is empty. An empty or unknown namespace gives `[]`.
- **Filter first, then rank.** Every record that passes the filter is a candidate, so `k`
  matches come back whenever `k` records pass, however far they are from the query.
- Rank the candidates by cosine similarity with `vector`, highest first. The score is that
  cosine, clamped to the range -1.0 to 1.0 against rounding errors, and not rounded otherwise.
  Equal scores go in ascending order of id, compared as strings, before the list is cut to `k`.
- Each `Match` holds a copy of the record's metadata, so changing it doesn't change the record.
  Neither the store nor the filter changes.

Normalising each vector once, when it is stored, turns every comparison into a plain dot
product. Qdrant, for example, normalises vectors on upload in a collection that uses cosine (as
of December 2026).

A filter is `None` or a dict, and `{}` is the same as `None`: every record passes. Each key is a
metadata field, and a record must pass every condition on every field. The operator names follow
a style several vector databases share, Pinecone and Chroma among them, though each has its own
details.

- A plain value, one that isn't a dict, means equal: `{"lang": "en"}` is the same as
  `{"lang": {"$eq": "en"}}`.
- A dict holds one or more operators, and all of them must hold, so
  `{"year": {"$gte": 2020, "$lt": 2025}}` is a range.
- `$eq` and `$ne`: equal and not equal.
- `$in` and `$nin`: the value is, or is not, one of the operand's values. The operand must be a
  list.
- `$gt`, `$gte`, `$lt` and `$lte`: the operand must be a number, an `int` or a `float` but not a
  `bool`. A record whose value is not a number, such as a string or a bool, fails the condition,
  without an error.
- A record that doesn't have the field fails every condition on that field, `$ne` and `$nin`
  included. So `{"visibility": {"$ne": "private"}}` never returns a record that forgot to say.
  Stores differ here (Chroma's `$nin`, for example, does match a record without the field, as of
  December 2026), so check yours before you rely on a negative filter.
- Check the whole filter before looking at any record. An unknown operator (anything not listed
  above, `$exists` included), an empty operator dict or an operand of the wrong type raises
  `ValueError`, even when no record would match.

## Examples

```python
store = VectorStore(2)
store.upsert("refunds", [1.0, 0.0], {"lang": "en", "year": 2024})    # True
store.upsert("invoices", [0.8, 0.6], {"lang": "en", "year": 2021})   # True
store.upsert("passwords", [0.0, 1.0], {"lang": "de", "year": 2025})  # True

store.query([1.0, 0.5], k=2)
# [Match(id="invoices", score=0.9838..., metadata={"lang": "en", "year": 2021}),
#  Match(id="refunds", score=0.8944..., metadata={"lang": "en", "year": 2024})]

store.query([1.0, 0.5], k=2, filter={"lang": "en", "year": {"$gte": 2022}})
# [Match(id="refunds", score=0.8944..., metadata={"lang": "en", "year": 2024})]

store.query([1.0, 0.0], k=1, filter={"lang": "de"})
# [Match(id="passwords", score=0.0, metadata={"lang": "de", "year": 2025})]

store.query([1.0, 0.0], k=3, filter={"lang": {"$exists": True}})  # raises ValueError
store.query([1.0, 0.0, 0.0], k=1)                                  # raises ValueError
```

```python
store.upsert("refunds", [0.6, 0.8], {"lang": "en"})  # False: replaced, "year" is gone
store.delete("invoices")                            # True
store.delete("invoices")                            # False: already gone
store.count()                                       # 2

store.upsert("refunds", [1.0, 0.0], {"lang": "fr"}, namespace="acme")  # True
store.count("acme")                                 # 1
store.query([1.0, 0.0], k=5, namespace="acme")
# [Match(id="refunds", score=1.0, metadata={"lang": "fr"})]
store.query([1.0, 0.0], k=5, namespace="globex")    # []
```

## Constraints

- `dimension` is at most 4,096, and every number in a vector is finite.
- A namespace holds at most 10,000 records.
- Metadata keys and filter fields are strings that don't start with `$`. Metadata values and
  filter values are strings, ints, floats or bools, and a list for `$in` and `$nin`. The tests
  never compare a bool with a number for equality.
