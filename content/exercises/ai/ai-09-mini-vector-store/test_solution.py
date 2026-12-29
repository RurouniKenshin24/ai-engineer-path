import math
import random

import pytest
from solution import Match, VectorStore

# No database and no network: every vector is written out in the tests, small enough to check
# by hand, and the expected scores are computed here with plain math.


def cosine(a: list[float], b: list[float]) -> float:
    """The expected score, computed independently of the solution."""
    return sum(x * y for x, y in zip(a, b, strict=True)) / (math.hypot(*a) * math.hypot(*b))


def ids(matches: list) -> list[str]:
    return [match.id for match in matches]


def help_centre() -> VectorStore:
    """Four help articles in two dimensions, at 0°, 30°, 60° and 90° from [1, 0]."""
    store = VectorStore(2)
    store.upsert("refunds", [1.0, 0.0], {"lang": "en", "year": 2024, "team": "billing"})
    store.upsert("invoices", [0.866, 0.5], {"lang": "en", "year": 2021, "team": "billing"})
    store.upsert("passwords", [0.5, 0.866], {"lang": "de", "year": 2025, "team": "accounts"})
    store.upsert("deliveries", [0.0, 1.0], {"lang": "en", "year": 2019})
    return store


# The given Match


def test_match_is_the_given_named_tuple():
    match = Match("a", 0.5, {"lang": "en"})
    assert match == ("a", 0.5, {"lang": "en"})
    assert (match.id, match.score, match.metadata) == ("a", 0.5, {"lang": "en"})


# The store and its dimension


@pytest.mark.parametrize("dimension", [0, -3, 2.5, "3", None])
def test_the_dimension_must_be_a_positive_int(dimension):
    with pytest.raises(ValueError):
        VectorStore(dimension)


def test_a_new_store_is_empty():
    store = VectorStore(3)
    assert store.count() == 0
    assert store.query([1.0, 0.0, 0.0], k=5) == [], "an empty namespace gives no matches"


@pytest.mark.parametrize("vector", [[1.0], [1.0, 0.0, 0.0], []], ids=["1", "3", "empty"])
def test_upsert_and_query_need_vectors_of_the_store_dimension(vector):
    store = help_centre()
    with pytest.raises(ValueError):
        store.upsert("new", vector, {})
    with pytest.raises(ValueError):
        store.query(vector, k=1)
    assert store.count() == 4, "a vector of the wrong dimension is not stored"


def test_zero_vectors_are_refused():
    store = help_centre()
    with pytest.raises(ValueError):
        store.upsert("blank", [0.0, 0.0], {})
    with pytest.raises(ValueError):
        store.query([0, 0], k=1)
    assert store.count() == 4


@pytest.mark.parametrize("vector", [[1.0], [0.0, 0.0]], ids=["wrong-dimension", "zero"])
def test_a_bad_query_vector_raises_even_when_the_namespace_has_no_records(vector):
    empty, other_tenant = VectorStore(2), help_centre()
    with pytest.raises(ValueError):
        empty.query(vector, k=1)
    with pytest.raises(ValueError):
        other_tenant.query(vector, k=1, namespace="initech")
    assert other_tenant.query([1.0, 0.0], k=1, namespace="initech") == [], (
        "with a valid vector, an unknown namespace gives []"
    )


def test_a_failed_upsert_leaves_the_old_record_as_it_was():
    store = help_centre()
    with pytest.raises(ValueError):
        store.upsert("refunds", [1.0, 0.0, 0.0], {"lang": "fr"})
    with pytest.raises(ValueError):
        store.upsert("refunds", [0.0, 0.0], {"lang": "fr"})
    top = store.query([1.0, 0.0], k=1)
    assert top == [Match("refunds", 1.0, {"lang": "en", "year": 2024, "team": "billing"})], (
        "a call that raises changes nothing"
    )


@pytest.mark.parametrize("bad", ["", 7, None])
def test_ids_and_namespaces_must_be_non_empty_strings(bad):
    store = help_centre()
    with pytest.raises(ValueError):
        store.upsert(bad, [1.0, 0.0], {})
    with pytest.raises(ValueError):
        store.upsert("ok", [1.0, 0.0], {}, namespace=bad)
    with pytest.raises(ValueError):
        store.delete(bad)
    with pytest.raises(ValueError):
        store.delete(bad, namespace="initech")
    with pytest.raises(ValueError):
        store.delete("refunds", namespace=bad)
    with pytest.raises(ValueError):
        store.count(bad)
    with pytest.raises(ValueError):
        store.query([1.0, 0.0], k=1, namespace=bad)
    assert store.count() == 4, "a call that raises changes nothing"


# Querying


def test_query_ranks_by_cosine_similarity_highest_first():
    store = help_centre()
    query = [0.9, 0.3]
    matches = store.query(query, k=4)
    assert ids(matches) == ["invoices", "refunds", "passwords", "deliveries"]
    for match, vector in zip(matches, [[0.866, 0.5], [1.0, 0.0], [0.5, 0.866], [0.0, 1.0]]):
        assert isinstance(match, Match)
        assert match.score == pytest.approx(cosine(query, vector), rel=1e-12)


def test_query_returns_at_most_k_matches():
    store = help_centre()
    assert ids(store.query([1.0, 0.1], k=2)) == ["refunds", "invoices"]
    assert ids(store.query([1.0, 0.1], k=1)) == ["refunds"]
    assert len(store.query([1.0, 0.1], k=10)) == 4, "fewer records than k: return them all"


@pytest.mark.parametrize("k", [0, -1])
def test_k_must_be_at_least_one_even_when_nothing_would_match(k):
    with pytest.raises(ValueError):
        help_centre().query([1.0, 0.0], k=k)
    with pytest.raises(ValueError):
        VectorStore(2).query([1.0, 0.0], k=k)


def test_the_score_is_the_cosine_so_length_does_not_win():
    store = VectorStore(2)
    store.upsert("long", [10.0, 10.0], {})
    store.upsert("close", [1.0, 0.1], {})
    matches = store.query([3.0, 0.0], k=2)
    assert ids(matches) == ["close", "long"], "rank by angle, not by dot product"
    assert matches[0].score == pytest.approx(cosine([3.0, 0.0], [1.0, 0.1]), rel=1e-12)
    assert matches[1].score == pytest.approx(math.sqrt(0.5), rel=1e-12)


def test_scores_can_be_negative():
    store = VectorStore(2)
    store.upsert("opposite", [-2.0, 0.0], {})
    store.upsert("across", [0.0, 5.0], {})
    matches = store.query([1.0, 0.0], k=2)
    assert ids(matches) == ["across", "opposite"]
    assert matches[0].score == pytest.approx(0.0, abs=1e-12)
    assert matches[1].score == pytest.approx(-1.0, rel=1e-12)


def test_scores_are_clamped_to_the_cosine_range():
    rng = random.Random(9)
    for _ in range(300):
        dims = rng.choice([3, 7, 16, 64])
        vector = [rng.uniform(-10, 10) for _ in range(dims)]
        store = VectorStore(dims)
        store.upsert("v", vector, {})
        for sign in (1, -1):
            factor = sign * rng.choice([0.001, 0.37, 3.0, 1e6])
            score = store.query([factor * x for x in vector], k=1)[0].score
            assert -1.0 <= score <= 1.0, f"{score!r} is outside -1..1: clamp the rounding error"
            assert score == pytest.approx(sign, rel=1e-12), "same or opposite direction"


def test_equal_scores_are_ordered_by_id_before_the_cut():
    store = VectorStore(2)
    for key in ["doc-3", "doc-2", "doc-10", "doc-1"]:
        store.upsert(key, [3.0, 4.0], {})
    store.upsert("far", [0.0, -1.0], {})
    matches = store.query([6.0, 8.0], k=3)
    assert ids(matches) == ["doc-1", "doc-10", "doc-2"], (
        "a tie goes to the smaller id, compared as strings, and ties are broken before cutting"
    )
    assert all(match.score == pytest.approx(1.0) for match in matches)


def test_query_does_not_change_the_store_or_the_filter():
    store = help_centre()
    where = {"lang": "en", "year": {"$gte": 2020}}
    before = {"lang": "en", "year": {"$gte": 2020}}
    first = store.query([1.0, 0.0], k=3, filter=where)
    assert store.query([1.0, 0.0], k=3, filter=where) == first
    assert where == before, "don't change the filter"
    assert store.count() == 4


# Upserts


def test_upsert_says_whether_the_id_was_new():
    store = VectorStore(2)
    assert store.upsert("a", [1.0, 0.0], {"v": 1}) is True
    assert store.upsert("a", [0.0, 1.0], {"v": 2}) is False, "the same id again replaces it"
    assert store.count() == 1, "an upsert never makes a second record with the same id"


def test_upsert_replaces_the_whole_record():
    store = VectorStore(2)
    store.upsert("a", [1.0, 0.0], {"title": "Refunds", "draft": True})
    store.upsert("b", [0.6, 0.8], {"title": "Invoices"})
    store.upsert("a", [0.0, 1.0], {"title": "Refunds, updated"})
    matches = store.query([0.0, 1.0], k=2)
    assert ids(matches) == ["a", "b"], "the new vector is used"
    assert matches[0] == Match("a", 1.0, {"title": "Refunds, updated"}), (
        "the new metadata replaces the old: old fields such as draft are gone"
    )
    assert store.query([0.0, 1.0], k=2, filter={"draft": True}) == []


def test_the_store_keeps_copies_of_what_it_is_given_and_returns_copies():
    store = VectorStore(2)
    vector = [1.0, 0.0]
    metadata = {"lang": "en"}
    store.upsert("a", vector, metadata)
    store.upsert("b", (0.6, 0.8), {"lang": "en"})
    vector[0], vector[1] = 0.0, -1.0
    metadata["lang"] = "fr"
    match = store.query([1.0, 0.0], k=1)[0]
    assert match == Match("a", 1.0, {"lang": "en"}), (
        "changing the caller's list or dict after an upsert must not change the record"
    )
    match.metadata["lang"] = "de"
    match.metadata["extra"] = 1
    assert store.query([1.0, 0.0], k=1)[0].metadata == {"lang": "en"}, (
        "changing a returned match's metadata must not change the record"
    )


def test_tuples_and_ints_are_vectors_too():
    store = VectorStore(3)
    store.upsert("a", (1, 2, 2), {})
    match = store.query((2, 4, 4), k=1)[0]
    assert match.id == "a"
    assert match.score == pytest.approx(1.0)
    assert isinstance(match.score, float)


# Deletes


def test_delete_removes_a_record_and_says_whether_it_was_there():
    store = help_centre()
    assert store.delete("invoices") is True
    assert store.count() == 3
    assert "invoices" not in ids(store.query([0.866, 0.5], k=4))
    assert store.delete("invoices") is False, "deleting again is not an error"
    assert store.delete("never-stored") is False
    assert store.count() == 3


def test_a_deleted_id_can_be_stored_again():
    store = help_centre()
    store.delete("refunds")
    assert store.upsert("refunds", [0.0, 1.0], {"lang": "fr"}) is True
    assert store.query([1.0, 0.0], k=4)[-1] == Match("refunds", 0.0, {"lang": "fr"})


def test_deleting_the_last_record_empties_the_namespace():
    store = VectorStore(2)
    store.upsert("only", [1.0, 0.0], {}, namespace="acme")
    assert store.delete("only", namespace="acme") is True
    assert store.count("acme") == 0
    assert store.query([1.0, 0.0], k=3, namespace="acme") == []


# Namespaces


def test_namespaces_keep_records_apart():
    store = VectorStore(2)
    store.upsert("guide", [1.0, 0.0], {"tenant": "acme"}, namespace="acme")
    store.upsert("guide", [0.0, 1.0], {"tenant": "globex"}, namespace="globex")
    store.upsert("faq", [0.6, 0.8], {"tenant": "globex"}, namespace="globex")

    assert store.count("acme") == 1 and store.count("globex") == 2
    assert store.count() == 0, "nothing was stored in the default namespace"
    assert ids(store.query([1.0, 0.0], k=5, namespace="acme")) == ["guide"]
    assert store.query([1.0, 0.0], k=5, namespace="globex")[1] == Match(
        "guide", 0.0, {"tenant": "globex"}
    ), "the same id in two namespaces is two separate records"
    assert store.query([1.0, 0.0], k=5) == [], "the default namespace is a namespace too"
    assert store.query([1.0, 0.0], k=5, namespace="initech") == []


def test_delete_touches_only_its_own_namespace():
    store = VectorStore(2)
    store.upsert("guide", [1.0, 0.0], {}, namespace="acme")
    store.upsert("guide", [1.0, 0.0], {}, namespace="globex")
    store.upsert("guide", [1.0, 0.0], {})
    assert store.delete("guide", namespace="globex") is True
    assert store.count("acme") == 1 and store.count() == 1 and store.count("globex") == 0
    assert store.delete("guide", namespace="initech") is False


def test_upsert_in_one_namespace_does_not_replace_another():
    store = VectorStore(2)
    assert store.upsert("guide", [1.0, 0.0], {"v": 1}, namespace="acme") is True
    assert store.upsert("guide", [0.0, 1.0], {"v": 2}, namespace="globex") is True
    assert store.query([1.0, 0.0], k=1, namespace="acme")[0].metadata == {"v": 1}


# Filters


def test_no_filter_and_an_empty_filter_both_match_everything():
    store = help_centre()
    everything = ids(store.query([1.0, 0.0], k=4))
    assert ids(store.query([1.0, 0.0], k=4, filter=None)) == everything
    assert ids(store.query([1.0, 0.0], k=4, filter={})) == everything
    assert len(everything) == 4


def test_a_plain_value_means_equal():
    store = help_centre()
    assert ids(store.query([1.0, 0.0], k=4, filter={"lang": "en"})) == [
        "refunds",
        "invoices",
        "deliveries",
    ]
    assert ids(store.query([1.0, 0.0], k=4, filter={"lang": {"$eq": "de"}})) == ["passwords"]
    assert ids(store.query([1.0, 0.0], k=4, filter={"year": 2021})) == ["invoices"]
    assert store.query([1.0, 0.0], k=4, filter={"lang": "fr"}) == []


def test_ne_in_and_nin():
    store = help_centre()
    query = [1.0, 0.0]
    assert ids(store.query(query, k=4, filter={"lang": {"$ne": "en"}})) == ["passwords"]
    assert ids(store.query(query, k=4, filter={"year": {"$in": [2019, 2025, 1999]}})) == [
        "passwords",
        "deliveries",
    ]
    assert ids(store.query(query, k=4, filter={"lang": {"$nin": ["de", "fr"]}})) == [
        "refunds",
        "invoices",
        "deliveries",
    ]
    assert store.query(query, k=4, filter={"lang": {"$in": []}}) == []


def test_range_operators_and_their_boundaries():
    store = help_centre()
    query = [1.0, 0.0]
    assert ids(store.query(query, k=4, filter={"year": {"$gt": 2021}})) == [
        "refunds",
        "passwords",
    ]
    assert ids(store.query(query, k=4, filter={"year": {"$gte": 2021}})) == [
        "refunds",
        "invoices",
        "passwords",
    ]
    assert ids(store.query(query, k=4, filter={"year": {"$lt": 2021}})) == ["deliveries"]
    assert ids(store.query(query, k=4, filter={"year": {"$lte": 2021}})) == [
        "invoices",
        "deliveries",
    ]
    assert ids(store.query(query, k=4, filter={"year": {"$gte": 2021.5}})) == [
        "refunds",
        "passwords",
    ], "a float bound works on int values"


def test_every_condition_must_hold():
    store = help_centre()
    query = [1.0, 0.0]
    assert ids(store.query(query, k=4, filter={"lang": "en", "year": {"$gte": 2020}})) == [
        "refunds",
        "invoices",
    ], "fields are combined with AND"
    assert ids(store.query(query, k=4, filter={"year": {"$gte": 2020, "$lt": 2025}})) == [
        "refunds",
        "invoices",
    ], "operators on one field are combined with AND too, which makes a range"
    assert store.query(query, k=4, filter={"lang": "de", "team": "billing"}) == []


def test_a_record_without_the_field_fails_every_condition_on_it():
    store = help_centre()  # deliveries has no team
    query = [0.0, 1.0]
    assert "deliveries" not in ids(store.query(query, k=4, filter={"team": {"$ne": "billing"}}))
    assert ids(store.query(query, k=4, filter={"team": {"$ne": "billing"}})) == ["passwords"]
    assert ids(store.query(query, k=4, filter={"team": {"$nin": ["billing"]}})) == ["passwords"]
    assert store.query(query, k=4, filter={"topic": {"$ne": "x"}}) == []
    assert store.query(query, k=4, filter={"topic": {"$lt": 5}}) == []


def test_a_value_that_is_not_a_number_fails_a_range_condition():
    store = VectorStore(2)
    store.upsert("text-year", [1.0, 0.0], {"year": "2024"})
    store.upsert("bool-year", [0.8, 0.6], {"year": True})
    store.upsert("int-year", [0.6, 0.8], {"year": 2024})
    for op in ["$gt", "$gte", "$lt", "$lte"]:
        bound = 2024 if op in ("$gte", "$lte") else (2000 if op == "$gt" else 3000)
        matches = store.query([1.0, 0.0], k=3, filter={"year": {op: bound}})
        assert ids(matches) == ["int-year"], (
            f"{op}: a string or a bool is not a number, so it fails, without an error"
        )


def test_the_filter_is_applied_before_the_top_k_is_taken():
    store = VectorStore(2)
    for n in range(20):
        store.upsert(f"near-{n:02}", [1.0, n / 100], {"lang": "en"})
    store.upsert("far-a", [-1.0, 0.2], {"lang": "fr"})
    store.upsert("far-b", [0.0, 1.0], {"lang": "fr"})
    store.upsert("far-c", [-1.0, -0.1], {"lang": "fr"})
    matches = store.query([1.0, 0.0], k=2, filter={"lang": "fr"})
    assert ids(matches) == ["far-b", "far-a"], (
        "filter first, then rank: k matches come back whenever k records pass the filter, "
        "however far they are from the query"
    )


@pytest.mark.parametrize(
    "where",
    [
        {"lang": {"$exists": True}},
        {"lang": {"eq": "en"}},
        {"lang": {"$regex": "e.*"}},
        {"lang": {}},
        {"lang": {"$in": "en"}},
        {"lang": {"$nin": "de"}},
        {"lang": {"$in": ("en", "de")}},
        {"year": {"$in": 2024}},
        {"lang": {"$in": {"en"}}},
        {"year": {"$gt": "2020"}},
        {"year": {"$lte": True}},
        {"year": {"$lt": None}},
        {"lang": "en", "year": {"$gte": 2020, "$between": [2020, 2025]}},
    ],
    ids=[
        "exists",
        "no-dollar",
        "regex",
        "empty-operators",
        "in-string",
        "nin-string",
        "in-tuple",
        "in-number",
        "in-set",
        "gt-string",
        "lte-bool",
        "lt-none",
        "one-bad-among-good",
    ],
)
def test_a_malformed_filter_raises_even_when_nothing_would_match(where):
    with pytest.raises(ValueError):
        help_centre().query([1.0, 0.0], k=4, filter=where)
    with pytest.raises(ValueError):
        VectorStore(2).query([1.0, 0.0], k=4, filter=where)


# All together


def test_a_small_multi_tenant_search():
    store = VectorStore(3)
    chunks = [
        ("acme", "handbook:0", [0.9, 0.1, 0.0], {"doc": "handbook", "lang": "en", "year": 2025}),
        ("acme", "handbook:1", [0.7, 0.7, 0.1], {"doc": "handbook", "lang": "en", "year": 2025}),
        ("acme", "policy:0", [0.8, 0.0, 0.6], {"doc": "policy", "lang": "en", "year": 2022}),
        ("acme", "policy-de:0", [0.9, 0.0, 0.4], {"doc": "policy", "lang": "de", "year": 2022}),
        ("globex", "handbook:0", [1.0, 0.0, 0.0], {"doc": "handbook", "lang": "en"}),
    ]
    for tenant, key, vector, metadata in chunks:
        assert store.upsert(key, vector, metadata, namespace=tenant) is True

    query = [1.0, 0.05, 0.1]
    where = {"lang": "en", "year": {"$gte": 2022}}
    matches = store.query(query, k=2, filter=where, namespace="acme")
    assert ids(matches) == ["handbook:0", "policy:0"]
    assert matches[0].score == pytest.approx(cosine(query, [0.9, 0.1, 0.0]), rel=1e-12)

    # The handbook is re-chunked into one chunk: replace chunk 0, delete chunk 1.
    assert store.upsert("handbook:0", [0.0, 0.0, 1.0], chunks[0][3], namespace="acme") is False
    assert store.delete("handbook:1", namespace="acme") is True
    assert ids(store.query(query, k=5, filter=where, namespace="acme")) == [
        "policy:0",
        "handbook:0",
    ]
    assert store.count("acme") == 3 and store.count("globex") == 1
