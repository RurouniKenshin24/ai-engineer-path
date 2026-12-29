# The API and the data model

## The API

Every file lives in a namespace: an account's own folder tree, or one
shared folder. A device calls the metadata API in the namespace's home
region, signed in as its user.

```text
POST /v1/ns/5512/commit                      one change to one file
     {"commit_id": "laptop7-c1042", "file_id": "f-301", "base_rev": 6,
      "cursor": 88102, "blocklist": ["a3f9", "07bc", "5d21"],
      "size": 11534336}
  →  200 {"status": "committed", "rev": 7, "seq": 88103}
  →  200 {"status": "missing", "upload": [{"hash": "07bc", "url": …}]}
  →  200 {"status": "conflict", "saved_as": "f-388", "seq": 88104}
  →  200 {"status": "refused", "reason": "deleted"}  re-sync (page 6)
POST /v1/ns/5512/move                        a rename or a move (page 6)
     {"commit_id": "laptop7-c1043", "entry_id": "f-9", "parent": "d-12",
      "name": "survey.pdf", "cursor": 88102}
  →  200 {"status": "moved", "seq": 88104}
  →  200 {"status": "refused", "reason": "cycle"}    or "deleted": re-sync
  →  200 {"status": "name_taken", "by": "f-77"}      pick another name
POST /v1/ns/5512/delete                      a file or folder (page 6)
     {"commit_id": "laptop7-c1044", "entry_id": "d-12", "cursor": 88102}
  →  200 {"status": "deleted", "kept": ["d-12", "f-301"], "seq": 88105}
POST /v1/ns/5512/restore  {"entry_id": "f-302"}   undelete, never refused

GET    /v1/ns/5512/changes?after=88102       journal entries, in order
GET    /v1/ns/5512/chunks?hashes=07bc,5d21   signed download URLs
POST   /v1/wait  {"cursors": {"5512": 88102}}   long poll: anything new?
GET    /v1/ns/5512/files/f-301/revisions     history, for restores
POST   /v1/ns/5512/members                   add a member with a role
DELETE /v1/ns/5512/members/u-77              remove a member
POST   /v1/ns/5512/links                     a link to a file or folder
POST   /v1/ns/5512/copy  {"from_ns": 640, "entry_id": "f-12"}
                                             copy from another namespace
```

A commit names the file, the revision the device last saw (`base_rev`) and
the file's chunks in order, its blocklist, each named by its SHA-256 hash
(shortened here). It answers in three main ways: done; upload these chunks
first; or someone changed the file meanwhile, so your version was kept as
a conflicted copy (page 6). The `commit_id` makes a retry safe. A new
file's commit carries a parent and a name instead of `file_id` and
`base_rev`, and its reply the new `file_id`; a new folder's has no
blocklist. Commits, moves and deletes carry the cursor the device had when
the change was made (page 6).

## The data model

```text
namespaces   key ns_id                  an account's tree or a shared folder
  ns_id 5512, kind shared, home_region eu, next_seq 88104, quota

entries      key (ns_id, entry_id)      the current tree
  entry_id f-301, parent d-12, name site-plan.dwg, kind file, rev 7,
  seq 88103, blocklist [a3f9 07bc 5d21], size 11534336,
  deleted_at null, deleted_seq null       set by the delete that removed it
  unique (ns_id, parent, folded name) among entries not deleted

journal      key (ns_id, seq)           every change, kept 30 days
  seq 88103, entry f-301, rev 7, what changed, device laptop7,
  commit_id laptop7-c1042; unique (ns_id, commit_id)

versions     key (ns_id, entry_id, rev) each version's blocklist
  replaced_at, released                 kept 30 days once replaced or deleted

chunks       key (ns_id, hash)          one row per stored chunk (page 7)
  size, state, refs, blob_key, last_used

members      key (ns_id, user_id)       role: owner, editor or viewer
mounts       key (user_id, ns_id)       where it appears: /Clients/Mill Lane
```

- **The namespace is the unit** of ordering (one journal, page 6),
  partitioning (all its rows on one shard, so a commit is a local
  transaction, page 7), permissions and deduplication (page 5). A shared
  folder is a namespace mounted into each member's tree.
- **Entries have a parent and a name, not a path,** and keep their ID when
  renamed or moved, so moving a folder of 10,000 files changes one row.
  The unique index catches two devices creating the same name. Names are
  compared case-folded and Unicode-normalised: by default Windows and macOS
  treat "Plan.pdf" and "plan.pdf" as one file, and Linux doesn't.
- **`rev` counts changes to one file's contents; `seq` orders every change
  in the namespace.** Renames, moves and deletes keep `rev`. A device's
  cursor for a namespace is the last `seq` it has applied, and each entry
  keeps the `seq` of its own last change, and of its delete if deleted.
  Deletes on page 6 use these and the journal's `device`.
- **History** is the versions table: restoring a version commits its
  blocklist again. A `restore` undeletes, never refused, reviving the
  entry, what was deleted with it and the folders above.
- **Across namespaces,** such as a file moved from a personal tree into a
  shared folder, the API copies on the server after checking both roles,
  commits in the target, and only then deletes in the source, unless it
  changed meanwhile, so a crash leaves a duplicate, never a loss.

## Sharing and permissions

Every call names a namespace, and the API checks the caller's role in it
first: viewers list and download; editors also commit, move, delete and
restore; owners manage members and links. Download URLs are issued per
chunk only after that check, and expire after 3 minutes.

Removing a member deletes their row on the primary. API servers cache roles
for at most 30 seconds, and S3, for example, checks a signed URL's expiry
when a request starts, letting a download under way finish (as of December
2026). So the last download ends within 30 seconds, plus 3 minutes, plus one
8 MiB chunk at 20 Mbit/s (3.4 seconds): under 4 minutes, inside page 1's 5.
Files already on the removed member's devices stay there. The app is told to
remove the folder, but nothing can force an offline or tampered device to
obey.

A link carries a random token too long to guess, an expiry and an optional
password, and each use is checked like a member's request. Finer rules, such
as permissions on single files or groups within groups, outgrow a members
table. A relationship-based authorization service then wins, such as
Google's Zanzibar, which its 2019 paper says stores trillions of
access-control lists and answers checks in under 10 ms at the 95th
percentile.

Sources: [Amazon S3, presigned URLs](https://docs.aws.amazon.com/AmazonS3/latest/userguide/using-presigned-url.html),
[Pang and others, Zanzibar](https://www.usenix.org/conference/atc19/presentation/pang).
