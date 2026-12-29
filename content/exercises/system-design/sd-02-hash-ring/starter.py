import hashlib
from collections.abc import Iterable

# Given: the hash every position on the ring comes from. Keep it as it is: the tests use the
# same function. Python's built-in hash() is no use here, since for strings it changes from
# one run to the next.


def stable_hash(text: str) -> int:
    """Return the first 8 bytes of the SHA-256 digest of text (encoded as UTF-8), read as a
    big-endian unsigned integer: a number from 0 to 2**64 - 1, the same in every run.
    """
    return int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")


class HashRing:
    """A consistent hash ring: each node sits at vnodes points, and each key belongs to a node.

    The ring is the numbers 0 to 2**64 - 1, with 0 coming again after 2**64 - 1.

    - The points of a node called node are stable_hash(f"{node}#{i}") for i = 0, 1, ...,
      vnodes - 1: "cache-a#0", "cache-a#1" and so on.
    - A key belongs to the node at the first point clockwise at or after stable_hash(key):
      the point with the smallest position that is >= the key's hash. A key whose hash is
      above every point wraps round to the point with the smallest position.
    - A tie: when points of two nodes have the same position, the point of the node whose
      name sorts first (Python's < on str) comes first, so that node gets the key. This holds
      whatever order the nodes were added in, and removing either node leaves the other's
      point in place.
    - Every hash goes through this module's stable_hash, called by name when it is needed:
      the tests replace it with a fake, before they make a ring, to make two points equal.
    """

    def __init__(self, nodes: Iterable[str] = (), *, vnodes: int = 100) -> None:
        """Make a ring with vnodes points for each node in nodes, adding them in order as add()
        does, so a node named twice raises ValueError.

        Raise ValueError if vnodes is below 1.
        """
        raise NotImplementedError

    def add(self, node: str) -> None:
        """Put node's vnodes points on the ring.

        Raise ValueError, changing nothing, if node is already on the ring.
        """
        raise NotImplementedError

    def remove(self, node: str) -> None:
        """Take all of node's points off the ring.

        Raise KeyError, changing nothing, if node is not on the ring.
        """
        raise NotImplementedError

    def node_for(self, key: str) -> str:
        """Return the node that key belongs to, by the rules in the class docstring.

        Raise LookupError if the ring has no nodes.
        """
        raise NotImplementedError

    @property
    def nodes(self) -> list[str]:
        """The nodes on the ring, sorted, as a new list each time: changing the list doesn't
        change the ring."""
        raise NotImplementedError


def keys_moved(keys: Iterable[str], before: HashRing, after: HashRing) -> int:
    """Return how many of keys belong to a different node in after than in before.

    keys may be any iterable, a generator included, and is read once. Each item counts on
    its own: a key listed twice that moves counts twice. Neither ring is changed. With no
    keys the answer is 0; otherwise an empty ring raises LookupError, as node_for does.
    """
    raise NotImplementedError
