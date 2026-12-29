from collections import Counter

import pytest
import solution
from solution import HashRing, keys_moved, stable_hash

# No network, no clock, no randomness: every position comes from stable_hash. A few tests
# swap in a fake stable_hash with positions chosen by hand, to make ties and edges easy to
# see; the rest use the real one.

REAL_HASH = stable_hash  # kept before any test swaps in a fake
CACHES = ["cache-a", "cache-b", "cache-c"]
KEYS = [f"user:{i}" for i in range(4_000)]


def use_fake_hash(monkeypatch, positions):
    """Make solution.stable_hash return positions[text] for the texts listed, and the real
    hash for any other text."""
    monkeypatch.setattr(solution, "stable_hash", lambda text: positions.get(text, REAL_HASH(text)))


def owners(ring, keys=KEYS):
    return [ring.node_for(key) for key in keys]


# stable_hash (given in the starter)


def test_stable_hash_is_as_given():
    # SHA-256 of the empty string starts e3 b0 c4 42 98 fc 1c 14
    assert stable_hash("") == 0xE3B0C44298FC1C14, "keep the starter's stable_hash as it is"
    assert stable_hash("cache-a#0") == 8_926_553_259_315_916_581
    assert all(0 <= stable_hash(key) < 2**64 for key in KEYS[:100])


# building a ring, and nodes


def test_a_new_ring_has_no_nodes():
    assert HashRing().nodes == []


def test_nodes_are_sorted():
    scrambled = ["db-4", "cache-c", "db-10", "cache-a", "db-2", "cache-b"]
    ring = HashRing(scrambled)
    ring.add("api-1")
    assert ring.nodes == ["api-1", "cache-a", "cache-b", "cache-c", "db-10", "db-2", "db-4"], (
        "nodes is sorted as Python sorts strings, whatever order they were added in"
    )


def test_nodes_can_come_from_any_iterable():
    ring = HashRing(name for name in ["cache-b", "cache-a"])
    assert ring.nodes == ["cache-a", "cache-b"], "read nodes from any iterable, a generator too"


def test_nodes_is_a_new_list_each_time():
    ring = HashRing(CACHES)
    listed = ring.nodes
    listed.append("cache-z")
    listed.remove("cache-a")
    assert ring.nodes == CACHES, "changing the list nodes returned must not change the ring"


@pytest.mark.parametrize("vnodes", [0, -1])
def test_vnodes_below_one_is_refused(vnodes):
    with pytest.raises(ValueError):
        HashRing(CACHES, vnodes=vnodes)


def test_a_node_named_twice_is_refused():
    with pytest.raises(ValueError):
        HashRing(["cache-a", "cache-b", "cache-a"])


# add and remove


def test_add_puts_a_node_on_the_ring():
    ring = HashRing(["cache-a", "cache-c"])
    ring.add("cache-b")
    assert ring.nodes == CACHES
    assert "cache-b" in owners(ring), "a node added to the ring should own some keys"


def test_adding_a_node_already_there_is_refused_and_changes_nothing():
    ring = HashRing(CACHES)
    before = owners(ring)
    with pytest.raises(ValueError):
        ring.add("cache-b")
    assert ring.nodes == CACHES
    assert owners(ring) == before, "a refused add must leave the ring as it was"


def test_removing_a_node_not_there_is_refused_and_changes_nothing():
    ring = HashRing(CACHES)
    before = owners(ring)
    with pytest.raises(KeyError):
        ring.remove("cache-z")
    assert ring.nodes == CACHES
    assert owners(ring) == before, "a refused remove must leave the ring as it was"


def test_remove_takes_every_point_of_the_node_off():
    ring = HashRing(CACHES)
    ring.remove("cache-b")
    assert ring.nodes == ["cache-a", "cache-c"]
    assert "cache-b" not in owners(ring), "after remove, no key may belong to the removed node"


def test_adding_a_removed_node_back_restores_every_key():
    ring = HashRing(CACHES)
    before = owners(ring)
    ring.remove("cache-a")
    ring.add("cache-a")
    assert owners(ring) == before, "a node's points depend only on its name and vnodes"


# node_for


def test_an_empty_ring_raises_lookup_error():
    with pytest.raises(LookupError):
        HashRing().node_for("user:1")


def test_removing_the_last_node_empties_the_ring():
    ring = HashRing(["cache-a"])
    ring.remove("cache-a")
    assert ring.nodes == []
    with pytest.raises(LookupError):
        ring.node_for("user:1")


def test_one_node_gets_every_key():
    assert set(owners(HashRing(["cache-a"]))) == {"cache-a"}


def test_the_first_point_at_or_after_the_key_wins(monkeypatch):
    # cache-a sits at 100 and cache-b at 200 (one point each); keys are placed around them.
    use_fake_hash(
        monkeypatch,
        {"cache-a#0": 100, "cache-b#0": 200, "k0": 0, "k100": 100, "k150": 150, "k200": 200},
    )
    ring = HashRing(["cache-a", "cache-b"], vnodes=1)
    assert ring.node_for("k0") == "cache-a", "a hash below every point goes to the first point"
    assert ring.node_for("k100") == "cache-a", "a hash exactly on a point belongs to that point"
    assert ring.node_for("k150") == "cache-b", "go clockwise: to the next point up, not down"
    assert ring.node_for("k200") == "cache-b", "a hash exactly on a point belongs to that point"


def test_a_hash_above_every_point_wraps_round_to_the_first(monkeypatch):
    use_fake_hash(monkeypatch, {"cache-a#0": 100, "cache-b#0": 200, "k201": 201, "top": 2**64 - 1})
    ring = HashRing(["cache-b", "cache-a"], vnodes=1)
    assert ring.node_for("k201") == "cache-a", "past the last point, wrap round to the first"
    assert ring.node_for("top") == "cache-a", "past the last point, wrap round to the first"


def test_a_key_on_a_real_point_belongs_to_that_node():
    # "cache-b#0" is a key whose hash is exactly cache-b's point 0; the next point up is
    # cache-a's, so "strictly after" would give cache-a.
    assert HashRing(CACHES).node_for("cache-b#0") == "cache-b"


def test_wrapping_round_with_real_hashes():
    points = sorted((REAL_HASH(f"{node}#{i}"), node) for node in CACHES for i in range(100))
    assert REAL_HASH("user:70") > points[-1][0]  # above cache-a's highest point
    assert points[0][1] == "cache-c"  # the lowest point is cache-c's
    assert HashRing(CACHES).node_for("user:70") == "cache-c", "wrap round to the lowest point"


def test_points_are_hashes_of_node_hash_i(monkeypatch):
    hashed = []

    def recording_hash(text):
        hashed.append(text)
        return REAL_HASH(text)

    monkeypatch.setattr(solution, "stable_hash", recording_hash)
    HashRing(["cache-a"], vnodes=3)
    assert {"cache-a#0", "cache-a#1", "cache-a#2"} <= set(hashed), (
        "a node's points are stable_hash(f'{node}#{i}') for i in range(vnodes), through"
        " solution.stable_hash"
    )
    assert "cache-a#3" not in hashed, "vnodes=3 means points 0, 1 and 2 only"


@pytest.mark.parametrize(
    "vnodes, expected",
    [
        (100, {"user:1": "cache-c", "user:42": "cache-b", "cart:7": "cache-a"}),
        (7, {"user:1": "cache-a", "user:42": "cache-a", "user:2": "cache-b"}),
        (1, {"user:1": "cache-b", "user:3": "cache-c", "user:42": "cache-b"}),
    ],
)
def test_known_keys_land_on_known_nodes(vnodes, expected):
    ring = HashRing(CACHES, vnodes=vnodes)
    found = {key: ring.node_for(key) for key in expected}
    assert found == expected, (
        f"with vnodes={vnodes}: check the points are stable_hash(f'{{node}}#{{i}}') for i from"
        " 0, and that a key goes clockwise to the first point at or after its hash"
    )


def test_the_order_nodes_are_added_in_does_not_matter():
    first = HashRing(["cache-a", "cache-b", "cache-c"])
    second = HashRing(["cache-c", "cache-a", "cache-b"])
    third = HashRing()
    for node in ["cache-b", "cache-c", "cache-a"]:
        third.add(node)
    assert owners(first) == owners(second) == owners(third)


# ties: points of two nodes at the same position


def test_a_tie_goes_to_the_node_whose_name_sorts_first(monkeypatch):
    use_fake_hash(
        monkeypatch, {"cache-a#0": 500, "cache-b#0": 500, "k": 400, "on": 500, "late": 900}
    )
    for order in (["cache-a", "cache-b"], ["cache-b", "cache-a"]):
        ring = HashRing(order, vnodes=1)
        assert ring.node_for("k") == "cache-a", f"added as {order}: the tie goes to cache-a"
        assert ring.node_for("on") == "cache-a", f"added as {order}: the tie goes to cache-a"
        assert ring.node_for("late") == "cache-a", f"added as {order}: wrapping, still cache-a"


def test_removing_one_tied_node_leaves_the_other_in_place(monkeypatch):
    use_fake_hash(monkeypatch, {"cache-a#0": 500, "cache-b#0": 500, "k": 400})
    ring = HashRing(["cache-a", "cache-b"], vnodes=1)
    ring.remove("cache-a")
    assert ring.node_for("k") == "cache-b", "cache-b's point at 500 must survive cache-a's removal"
    ring.add("cache-a")
    ring.remove("cache-b")
    assert ring.node_for("k") == "cache-a", "cache-a's point at 500 must survive cache-b's removal"


# what moves when the ring changes


def test_adding_a_node_moves_keys_only_to_the_new_node():
    four = HashRing(["n1", "n2", "n3", "n4"])
    five = HashRing(["n1", "n2", "n3", "n4", "n5"])
    for key, old, new in zip(KEYS, owners(four), owners(five), strict=True):
        assert old == new or new == "n5", f"{key} moved from {old} to {new}, not to the new node"


def test_removing_a_node_moves_only_its_keys():
    four = HashRing(["n1", "n2", "n3", "n4"])
    three = HashRing(["n1", "n2", "n4"])
    for key, old, new in zip(KEYS, owners(four), owners(three), strict=True):
        assert (old != new) == (old == "n3"), f"{key}: {old} -> {new}; only n3's keys move"


def test_many_points_spread_keys_evenly():
    counts = Counter(owners(HashRing([f"cache-{x}" for x in "abcde"])))
    # five nodes, 4,000 keys: a fair share is 800 each
    assert len(counts) == 5
    assert all(600 <= count <= 1_000 for count in counts.values()), (
        f"with 100 points each, every node should get roughly 800 of 4,000 keys: {counts}"
    )


# keys_moved


def test_keys_moved_counts_the_keys_that_change_node():
    four = HashRing(["n1", "n2", "n3", "n4"])
    five = HashRing(["n1", "n2", "n3", "n4", "n5"])
    keys = [f"user:{i}" for i in range(10_000)]
    # about a fifth, n5's share of the ring, is expected to move
    assert keys_moved(keys, four, five) == 1_613


def test_keys_moved_agrees_with_node_for():
    three = HashRing(CACHES)
    four = HashRing([*CACHES, "cache-d"], vnodes=100)
    expected = sum(three.node_for(key) != four.node_for(key) for key in KEYS)
    assert keys_moved(KEYS, three, four) == expected
    assert keys_moved(KEYS, four, three) == expected, "moving back moves the same keys"


def test_keys_moved_reads_a_generator_once():
    four = HashRing(["n1", "n2", "n3", "n4"])
    five = HashRing(["n1", "n2", "n3", "n4", "n5"])
    expected = keys_moved(list(KEYS), four, five)
    assert keys_moved((key for key in KEYS), four, five) == expected


def test_keys_moved_counts_a_repeated_key_each_time(monkeypatch):
    use_fake_hash(monkeypatch, {"cache-a#0": 100, "cache-b#0": 200, "x": 150})
    before = HashRing(["cache-a"], vnodes=1)
    after = HashRing(["cache-a", "cache-b"], vnodes=1)
    assert keys_moved(["x"], before, after) == 1  # x moves from cache-a to cache-b
    assert keys_moved(["x", "x"], before, after) == 2, "each item counts, repeats included"


def test_keys_moved_with_no_keys_is_zero():
    assert keys_moved([], HashRing(CACHES), HashRing(["cache-a"])) == 0
    assert keys_moved([], HashRing(), HashRing()) == 0


def test_keys_moved_with_an_empty_ring_raises_lookup_error():
    with pytest.raises(LookupError):
        keys_moved(["user:1"], HashRing(), HashRing(CACHES))
    with pytest.raises(LookupError):
        keys_moved(["user:1"], HashRing(CACHES), HashRing())


def test_keys_moved_changes_neither_ring():
    before, after = HashRing(CACHES), HashRing(["cache-a", "cache-b"])
    owned_before, owned_after = owners(before), owners(after)
    keys_moved(KEYS, before, after)
    assert (before.nodes, after.nodes) == (CACHES, ["cache-a", "cache-b"])
    assert (owners(before), owners(after)) == (owned_before, owned_after)


def test_the_same_nodes_move_nothing():
    ring = HashRing(CACHES)
    assert keys_moved(KEYS, ring, ring) == 0
    assert keys_moved(KEYS, ring, HashRing(reversed(CACHES))) == 0
