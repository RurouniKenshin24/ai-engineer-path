# Deep dive: sync and conflicts

## One order per namespace

Each change takes the next sequence number from the namespace's row, in its
transaction: one order that every device replays, whatever its clock says.

A device keeps, per namespace, its cursor and each file's last synced
`rev` and hash. A file whose disk copy differs from that is a local
change, committed on the synced `rev`, even after days offline: if
someone changed the file meanwhile, the commit fails its check and
becomes a conflicted copy.

## The commit

```text
BEGIN;
UPDATE namespaces SET next_seq = next_seq + 1   -- 1. the folder's lock
 WHERE ns_id = 5512 RETURNING next_seq - 1;              -- seq 88103
SELECT hash FROM chunks WHERE ns_id = 5512              -- 2. stored?
   AND hash IN ('a3f9', '07bc', '5d21') AND state = 'live'
   FOR UPDATE;          -- fewer rows than distinct hashes: "missing"
UPDATE entries SET rev = rev + 1, seq = 88103, blocklist = …, size = …,
       deleted_at = null, deleted_seq = null
 WHERE ns_id = 5512 AND entry_id = 'f-301' AND rev = 6;
                        -- 3. 0 rows: save a conflicted copy instead
INSERT INTO journal VALUES (5512, 88103, 'f-301', 7, …, 'laptop7-c1042');
INSERT INTO versions …;  UPDATE chunks SET refs = refs + 1 …;
INSERT INTO outbox …;                               -- 4. for notifiers
COMMIT;
```

Every change and page 7's history job take the namespace row first, so a
folder's changes run one at a time and can't deadlock. Step 3 is topic 4's
optimistic locking (Consistency and reliability): of two commits on base 6,
exactly one matches a row. A "missing" answer rolls back; upload URLs
come from a separate transaction.

## Two devices, one file

```text
 1  laptop ──► API    commit f-301 on base rev 6
 2  API ──► DB        rev is 6: now rev 7, seq 88103
 3  desktop ──► API   commit f-301 on base rev 6, seconds later
 4  API ──► DB        rev is 7, not 6: insert f-388, seq 88104
 5  API ──► desktop   conflict, yours is f-388: "site-plan (conflicted
                      copy, desktop-4, 2026-12-28).dwg"
 6  desktop ──► API   changes after 88102: f-301 rev 7, f-388
 7  desktop           replace its file with rev 7, keep f-388
```

The losing commit becomes a new file in the same transaction, so both
versions survive a lost reply; as of December 2026, Dropbox's help pages
likewise call the last save the conflicted copy. Other rules:

- **`rev` counts content changes only.** Renames, moves and deletes keep
  it, so an edit on rev 6 still applies after a move.
- **Two new files with one name:** the second becomes a conflicted copy.
- **A move putting a folder inside itself** is refused under the lock.

## Deletes

Every change and delete carries the cursor its device had when it was made.
A delete is not a change: it marks the file, or the folder and every entry
under it, deleted, recording its `seq` and `deleted_at`, but skips what
other devices created, edited, moved, renamed or restored after its cursor,
with everything under such a folder; those keep the folders above them.
Entries already deleted stay deleted. A device's own operations, which the
journal's `device` shows, never count against each other and apply in the
order made (past the journal's 30 days, any later change counts):

```text
 1  laptop            offline at cursor 88102: moves f-9 into d-12, then
                      deletes d-12
 2  desktop ──► API   commit f-301, inside d-12, on rev 6: rev 7, seq 88103
 3  laptop ──► API    move f-9 into d-12 (seq 88104), then delete d-12
 4  API ──► DB        only f-301 changed by another device: keep it and
                      d-12; mark the rest, f-9 too, deleted at seq 88105
 5  API ──► laptop    deleted, except d-12 and f-301: fetch them
 6  tablet ──► API    offline since 88100: rename f-302, in d-12, to v2.dwg
 7  API ──► DB        the laptop deleted f-302 at 88105, after the tablet's
                      cursor: revive it, as v2.dwg, seq 88106
```

A change revives only deletions by another device after its own cursor. An
edit, create or move reaching a deletion its device had seen is refused, and
the device re-syncs; a restore (page 3) never is:

```text
a change that reaches          revives
a deleted file it edits        the file and the deleted folders above it
a deleted folder it creates    that folder and the deleted folders above
in or moves something into     it, not its other contents
an entry it moves or renames   the entry, the folders above its new place,
                               and for a folder every entry under it
                               deleted by another device after the
                               mover's cursor and not by the mover, even
                               if the folder is live again
```

A revived entry whose name is now taken is renamed. As one transaction with
a `commit_id`, the delete survives a crash or a retry. Under the lock, the
purge removes what `deleted_at` shows deleted for 30 days (page 7).

## Failures

- **A lost reply:** the retry's `commit_id` is found in the journal, under
  the lock, and gets the first answer, not a conflict with itself.
- **Offline for over 30 days:** the journal has moved on, so the changes
  call answers "reset", as Dropbox's API does for expired cursors (as of
  December 2026). The device lists the tree and compares it with its synced
  state; what its changes would revive but the purge removed returns as new,
  from its copies, folders recreated.

## Alternatives

- **Last writer wins** by timestamp silently drops an edit.
- **Locks** suit unmergeable files such as drawings: an admin-breakable
  lease of, say, 4 hours, which offline devices can't take.
- **Version vectors,** a counter per device, detect concurrent edits
  without a central order; Syncthing, peer-to-peer, renames the older
  version as a `.sync-conflict-…` copy (as of December 2026).

## What a staff-level interviewer adds

- **A hot folder** commits one change at a time, a few milliseconds each
  with a standby's confirmation: a few hundred a second, then rate
  limiting.
- **Big changes hold the lock longer:** a save updates a row per chunk,
  about 460 for 2 GB, and a delete a row per entry; a sweep for unlisted
  chunks, not counting, avoids the first.

Sources: [Dropbox Help, conflicted copies](https://help.dropbox.com/organize/conflicted-copy),
[Dropbox, detecting changes](https://docs.dropboxapi.com/dropbox-api/docs/detecting-changes),
[Syncthing, Block Exchange Protocol](https://docs.syncthing.net/specs/bep-v1.html),
[Syncthing, conflicting changes](https://docs.syncthing.net/users/syncing.html).
