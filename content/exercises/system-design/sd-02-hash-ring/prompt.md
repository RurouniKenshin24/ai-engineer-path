# Consistent hash ring

A cache tier or a partitioned database spreads its keys over several nodes, and every client
must agree on which node holds which key. The obvious rule, `hash(key) % N`, works until N
changes. Add a fourth cache to three and about three keys in four now map to a different
node: the caches miss on most of them at once, and the database behind them takes the load.
In a storage tier, every one of those keys is data to copy across the network.

A consistent hash ring fixes that. Nodes and keys are hashed onto the same circle of
numbers, and each key belongs to the first node point clockwise from it. A new node takes
over only the keys that now fall just before its points, and a node that leaves hands only
its own keys on. Giving each node many points, called virtual nodes, evens out how many keys
each one gets, and spreads a leaving node's keys over all the others instead of one
neighbour. The Dynamo design and databases such as Cassandra place data this way, and
interviewers ask you to explain it, or sketch it, when a design spreads keys over nodes.

## Task

The starter gives you `stable_hash(text)`: the first 8 bytes of the text's SHA-256 digest,
read as a big-endian number from 0 to 2**64 - 1. Keep it as it is: the tests use the same
function. Build a `HashRing` class and a `keys_moved` function.

- `HashRing(nodes=(), *, vnodes=100)` puts each node in `nodes` on the ring, in order, as
  `add` does, so a node named twice raises `ValueError`. Raise `ValueError` if `vnodes` is
  below 1.
- The ring is the numbers 0 to 2**64 - 1, and after 2**64 - 1 comes 0 again. The points of a
  node called `node` are `stable_hash(f"{node}#{i}")` for `i` from 0 to `vnodes - 1`: for
  `cache-a`, the hashes of `"cache-a#0"`, `"cache-a#1"` and so on.
- `node_for(key)` returns the node at the first point clockwise at or after
  `stable_hash(key)`: the point with the smallest position that is at least the key's hash.
  If the key's hash is above every point, wrap round to the point with the smallest
  position. Raise `LookupError` if the ring has no nodes.
- A tie: if points of two nodes have the same position, the node whose name sorts first
  (Python's `<` on strings) comes first and gets the key, whatever order the nodes were added
  in. Removing either node leaves the other's point where it was. Two labels almost never
  hash to the same 64-bit number, so the tests make a tie with a fake `stable_hash`. For
  that to work, take every hash by calling the module's `stable_hash` by name.
- `add(node)` puts the node's points on the ring. Raise `ValueError`, changing nothing, if
  the node is already there.
- `remove(node)` takes all of the node's points off. Raise `KeyError`, changing nothing, if
  the node isn't there.
- `nodes` is a property: the nodes on the ring, sorted, as a new list each time, so changing
  the list doesn't change the ring.
- `keys_moved(keys, before, after)` returns how many of `keys` belong to a different node in
  `after` than in `before`. Read `keys` once, since it may be a generator. Each item counts
  on its own, so a key listed twice that moves counts twice. Change neither ring. With no
  keys the answer is 0; otherwise an empty ring raises `LookupError`, as `node_for` does.

Keep the points in a sorted list of `(position, node)` pairs and the tie rule comes for free.
The `bisect` module then finds a key's point by binary search, rather than a scan of every
point.

## Examples

```python
ring = HashRing(["cache-a", "cache-b", "cache-c"])
ring.nodes                 # ['cache-a', 'cache-b', 'cache-c']
ring.node_for("user:42")   # 'cache-b'
ring.node_for("cart:7")    # 'cache-a'
ring.node_for("cache-b#0") # 'cache-b': its hash is cache-b's point 0
ring.node_for("user:70")   # 'cache-c': above every point, so it wraps

keys = [f"user:{i}" for i in range(4_000)]
bigger = HashRing(["cache-a", "cache-b", "cache-c", "cache-d"])
keys_moved(keys, ring, bigger)  # 1058, about a quarter, all to cache-d
# hash % 3 against hash % 4 moves 2,973 of the same 4,000 keys

ring.add("cache-a")              # raises ValueError
ring.remove("cache-z")           # raises KeyError
HashRing().node_for("user:42")   # raises LookupError
HashRing(["cache-a"], vnodes=0)  # raises ValueError
```

Virtual nodes at work: with `vnodes=1`, the same three caches get 465, 2,668 and 867 of
those 4,000 keys; with the default 100, they get 1,297, 1,420 and 1,283.

## Where this fits

The System design course's topic 2, Data, and its project cover what a real system adds:

- **Replicas.** A database stores each key on the next few distinct nodes clockwise, not just
  the first, so that losing one node loses no data.
- **Weights.** A node with twice the capacity can be given twice the points.
- **Agreement.** Every client and node must see the same list of nodes. Real systems spread
  it by gossip or keep it in a coordination service.
- **Moving the data.** `keys_moved` counts the keys that change node; a real system must copy
  them before the new node serves reads, or fetch them on a miss.

## Constraints

- Node names and keys are strings. A ring has at most 50 nodes, and `vnodes` is at most
  1,000.
- Standard library only. Never use the built-in `hash()`, which changes between runs.
