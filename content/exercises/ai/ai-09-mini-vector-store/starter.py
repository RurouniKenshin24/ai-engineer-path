from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

# Given: what query returns. The tests create and compare Match values, so keep it as it is.


class Match(NamedTuple):
    """One query result: the record's id, its score and a copy of its metadata."""

    id: str
    score: float
    metadata: dict[str, Any]


class VectorStore:
    """An in-memory vector store: records in namespaces, exact top-k search by cosine.

    VectorStore(dimension) holds vectors of exactly that many numbers; dimension must be an
    int of 1 or more, otherwise ValueError. A record is an id, a vector and a metadata dict,
    and it lives in one namespace. Namespaces never see each other's records, and the same id
    may exist in several. ids and namespaces are non-empty strings: anything else raises
    ValueError in every method. A call that raises changes nothing.

    A vector is a list or tuple of numbers (int or float). Every vector given to upsert or
    query must have exactly dimension numbers and must not be all zeros (a zero vector has no
    direction); otherwise ValueError.
    """

    def __init__(self, dimension: int) -> None:
        raise NotImplementedError

    def upsert(
        self,
        id: str,
        vector: Sequence[float],
        metadata: Mapping[str, Any],
        namespace: str = "default",
    ) -> bool:
        """Insert the record, or replace the whole record if the id is already in the namespace.

        Replacing keeps nothing of the old record: its vector and every old metadata field are
        gone. Return True if the id was new in that namespace, False if a record was replaced.
        The store keeps its own copies of vector and metadata, so changing the caller's list
        or dict afterwards doesn't change the record.
        """
        raise NotImplementedError

    def delete(self, id: str, namespace: str = "default") -> bool:
        """Remove the record; return True if it was there, False if not (never an error).

        Only the given namespace is touched.
        """
        raise NotImplementedError

    def count(self, namespace: str = "default") -> int:
        """The number of records in the namespace; 0 for one that holds none."""
        raise NotImplementedError

    def query(
        self,
        vector: Sequence[float],
        k: int,
        filter: Mapping[str, Any] | None = None,
        namespace: str = "default",
    ) -> list[Match]:
        """Return the k records in the namespace that pass filter and are closest to vector.

        k must be 1 or more, and vector must be valid (ValueError, even when the namespace is
        empty). An unknown or empty namespace gives [].

        Filter first, then rank: every record in the namespace that passes the filter is a
        candidate, so k matches come back whenever k records pass. Rank the candidates by
        cosine similarity with vector, highest first; the score is that cosine, clamped to
        -1.0..1.0 and not rounded. Equal scores go in ascending order of id (as strings),
        before cutting to k. Each Match holds a copy of the record's metadata, so changing it
        doesn't change the record. Neither the store nor the filter is changed.

        filter is None or a dict, and {} is the same as None: every record passes. Each key is
        a metadata field, and a record must pass every condition, on every field:
        - a plain value (not a dict) means equal: {"lang": "en"} is {"lang": {"$eq": "en"}}
        - a dict holds one or more operators, all of which must hold:
          {"year": {"$gte": 2020, "$lt": 2025}}
        - "$eq", "$ne": equal, not equal
        - "$in", "$nin": the value is, or is not, in the operand, which must be a list
        - "$gt", "$gte", "$lt", "$lte": the operand must be a number (int or float, not a
          bool); a record whose value is not a number (a string or a bool) fails the
          condition, without an error
        - a record without the field fails every condition on that field, "$ne" and "$nin"
          included
        The filter is checked before any record: an unknown operator (anything else,
        "$exists" included), an empty operator dict, or an operand of the wrong type raises
        ValueError, even when no record would match.
        """
        raise NotImplementedError
