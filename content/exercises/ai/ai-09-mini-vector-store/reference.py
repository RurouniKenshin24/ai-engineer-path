import heapq
import math
import operator
from collections.abc import Mapping, Sequence
from typing import Any, NamedTuple

# Given: what query returns. The tests create and compare Match values, so keep it as it is.


class Match(NamedTuple):
    """One query result: the record's id, its score and a copy of its metadata."""

    id: str
    score: float
    metadata: dict[str, Any]


_RANGE = {"$gt": operator.gt, "$gte": operator.ge, "$lt": operator.lt, "$lte": operator.le}


def _is_number(value: Any) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def _check_name(what: str, value: Any) -> None:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{what} must be a non-empty string, not {value!r}")


def _conditions(where: Mapping[str, Any] | None) -> list[tuple[str, str, Any]]:
    """The filter as (field, operator, operand) triples, each checked before any record is."""
    conditions = []
    for field, condition in (where or {}).items():
        if not isinstance(condition, Mapping):
            conditions.append((field, "$eq", condition))
            continue
        if not condition:
            raise ValueError(f"{field}: an operator dict needs at least one operator")
        for op, operand in condition.items():
            if op in ("$in", "$nin") and not isinstance(operand, list):
                raise ValueError(f"{field}: {op} needs a list, not {operand!r}")
            if op in _RANGE and not _is_number(operand):
                raise ValueError(f"{field}: {op} needs a number, not {operand!r}")
            if op not in ("$eq", "$ne", "$in", "$nin", *_RANGE):
                raise ValueError(f"{field}: unknown operator {op!r}")
            conditions.append((field, op, operand))
    return conditions


def _holds(metadata: Mapping[str, Any], field: str, op: str, operand: Any) -> bool:
    if field not in metadata:
        return False  # a missing field fails every condition, $ne and $nin included
    value = metadata[field]
    if op == "$eq":
        return value == operand
    if op == "$ne":
        return value != operand
    if op == "$in":
        return value in operand
    if op == "$nin":
        return value not in operand
    return _is_number(value) and _RANGE[op](value, operand)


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
        if not isinstance(dimension, int) or isinstance(dimension, bool) or dimension < 1:
            raise ValueError(f"dimension must be an int of 1 or more, not {dimension!r}")
        self.dimension = dimension
        # namespace -> id -> (unit vector, metadata); a namespace exists while it has records
        self._records: dict[str, dict[str, tuple[tuple[float, ...], dict[str, Any]]]] = {}

    def _unit(self, vector: Sequence[float]) -> tuple[float, ...]:
        """vector scaled to length 1, so that a dot product of two of them is their cosine."""
        if len(vector) != self.dimension:
            raise ValueError(f"expected {self.dimension} numbers, got {len(vector)}")
        length = math.hypot(*vector)
        if length == 0:
            raise ValueError("a zero vector has no direction")
        return tuple(x / length for x in vector)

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
        _check_name("id", id)
        _check_name("namespace", namespace)
        record = (self._unit(vector), dict(metadata))
        records = self._records.setdefault(namespace, {})
        is_new = id not in records
        records[id] = record
        return is_new

    def delete(self, id: str, namespace: str = "default") -> bool:
        """Remove the record; return True if it was there, False if not (never an error).

        Only the given namespace is touched.
        """
        _check_name("id", id)
        _check_name("namespace", namespace)
        records = self._records.get(namespace)
        if records is None or id not in records:
            return False
        del records[id]
        if not records:
            del self._records[namespace]
        return True

    def count(self, namespace: str = "default") -> int:
        """The number of records in the namespace; 0 for one that holds none."""
        _check_name("namespace", namespace)
        return len(self._records.get(namespace, {}))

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
        if not isinstance(k, int) or k < 1:
            raise ValueError(f"k must be 1 or more, not {k!r}")
        _check_name("namespace", namespace)
        unit = self._unit(vector)
        conditions = _conditions(filter)
        scored = [
            (max(-1.0, min(1.0, math.sumprod(unit, stored))), key, metadata)
            for key, (stored, metadata) in self._records.get(namespace, {}).items()
            if all(_holds(metadata, *condition) for condition in conditions)
        ]
        best = heapq.nsmallest(k, scored, key=lambda item: (-item[0], item[1]))
        return [Match(key, score, dict(metadata)) for score, key, metadata in best]
