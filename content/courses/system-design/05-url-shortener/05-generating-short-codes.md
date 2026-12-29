# Generating short codes

A code of 7 base62 characters (page 3) must be unique forever, hard to
guess from its neighbours, and cheap to make, up to 3,000 a second.

## Three ways to make a code

**A counter, handed out in ranges.** Rather than ask one database for
every number, a coordinator hands each API server a range of, say, 10,000
numbers to issue from memory. Its state and its one atomic step:

```text
code_ranges        one row, in PostgreSQL or any store with atomic,
                   durable writes
  name        text     'codes'
  next_start  bigint   41,270,000

UPDATE code_ranges SET next_start = next_start + 10000
 WHERE name = 'codes'
 RETURNING next_start - 10000 AS range_start;
```

Concurrent updates wait for the row's lock and then apply to the new value,
so no range goes out twice. Servers fetch the next range before the current
one runs out, and the burst of 3,000 a second costs 0.3 range requests a
second. A restart loses the rest of a range: 30 servers deployed daily for
10 years waste at most about 1.1 billion numbers, 0.03% of the space.
Counters never collide unless a range is handed out twice, but they are
guessable: `k7Rt2Qb` follows `k7Rt2Qa`. A keyed permutation of 0 to
62^7 − 1, such as format-preserving encryption, applied to each number
makes neighbours look unrelated and keeps every code distinct.

**A hash of the URL.** Encode a hash such as SHA-256 of the target, reduced
modulo 62^7: the same URL always gets the same code, with no coordination.
But a truncated hash collides like a random code, and each clash needs a
salt and a second hash. Sameness is wrong here, too: two customers
shortening one URL need separate counts and takedowns, and a campaign's
personal links to one page must differ. Hashing wins for a public
shortener that wants one link per URL.

**Random codes.** Draw 7 characters from a cryptographically secure
generator, such as Python's `secrets`, not the `random` module, which is
meant for modelling and simulation. Insert only if absent; on a clash, draw
again.

```python
import secrets

def random_code(length: int = 7) -> str:
    # ALPHABET: the 62 characters from page 3
    return "".join(secrets.choice(ALPHABET) for _ in range(length))
```

## Collisions, with numbers

Random codes clash sooner than intuition says. With N possible codes, the
chance of at least one clash passes 50% after about √(2N ln 2) codes: about
2.2 million for 3.52 trillion, under 7 hours of creations. Every insert
must be conditional. Retries stay rare: with n links stored, a
fresh code is taken with probability n / N, 0.08% after a year and 1.7% at
60 billion. A Bloom filter to skip the store would need about 72 GB at 1%
false positives, and the conditional insert checks anyway.

Density limits secrecy too. At 60 billion links, 1 random 7-character code
in 59 is live, however codes are made. Rate-limit lookups of unknown codes,
and give private pages longer codes (at 12 characters, about 1 in 54
billion) or make the page check who is asking.

## Choosing, and failures

Counter ranges with a permutation never retry and stay unique across
regions, but need a coordinator. Random codes share nothing but a
conditional insert that must see every link. Either is sound here.

- **The coordinator is down:** servers use up their ranges, then fall back
  to random codes or stop creating.
- **A range is handed out twice,** say after a restore from an old backup:
  the conditional insert rejects each repeat. Alert on any counter clash.
- **A badly seeded generator** repeats codes across servers, and the clash
  rate leaps above n / N. Alert on that too.

## Staff-level follow-ups

- **Multi-region:** with a leader per region, random codes can clash
  unseen. Use a region prefix, or counter ranges.
- **Migration:** when 7 characters run short, new codes get 8. Old codes
  stay valid and are never reissued.
- **Key rotation:** a new permutation key can map new numbers onto old
  codes, another reason to keep the conditional insert.

Sources: [PostgreSQL, Read Committed](https://www.postgresql.org/docs/current/transaction-iso.html),
[PostgreSQL, UPDATE](https://www.postgresql.org/docs/current/sql-update.html),
[Python secrets](https://docs.python.org/3/library/secrets.html),
[Broder and Mitzenmacher, Bloom filter survey](https://www.eecs.harvard.edu/~michaelm/postscripts/im2005b.pdf).
