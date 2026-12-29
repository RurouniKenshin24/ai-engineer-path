# The brief

Your company sells a file-sync service to small firms, such as architects,
accountants, design studios, clinics and law offices, and to households.
Everyone installs a desktop app on Windows, macOS or Linux that keeps one
folder the same on every computer they use; phone apps and a web view
browse, upload and share.

Today's system copies whole files on every save, and when two people save
the same file at once, one of them quietly loses their work. You are asked
to design its replacement.

## Who uses it

- **People at small firms,** from 2 to 500 staff (the largest customer has
  5,000), work in shared project folders. Architects save drawing files of
  200 MB to 2 GB several times an hour; others edit documents and
  spreadsheets. Two colleagues sometimes save the same file within minutes.
- **Households** sync documents and every photo their phones take.
- **A firm's clients** get a shared folder or a link, to send receipts to
  an accountant or approve an architect's drawings.
- **Firm admins** add and remove members; a leaver's access must end.
- **Laptops go offline** for days on building sites and holidays, and must
  keep working.

## The scale (assumptions)

- 20 million accounts. On an average day 7 million people use the service.
- At the busiest hour, 12 million devices are online, waiting for changes.
- An average account stores 15 GB in 6,000 files. Files run up to 50 GB.
- Each daily user adds, saves, moves or deletes about 50 files a day. The
  busiest hour runs at 3 times the average rate.
- An average change brings 1.2 MB of content the service lacks and
  reaches 1.6 other devices (the person's own and shared-folder members').
- Every version of every file, and every deleted file, can be restored for
  30 days.
- Two regions, North America and Europe. Each account belongs to one, and
  European firms' files must stay in Europe.

## The hard constraints

- **No edit is lost.** Once the app shows a file as synced, losing a data
  centre doesn't lose it. When two devices change the same file, both
  versions are kept; nothing is overwritten without a trace.
- **Changes appear fast.** A change to a file under 10 MB reaches every
  other online device that syncs the folder within 15 seconds in 99% of
  cases, on connections of at least 20 Mbit/s each way.
- **Only changes travel.** A small edit inside a 2 GB file uploads no more
  than about 20 MB. An interrupted upload or download carries on where it
  stopped, repeating no more than 10 MB.
- **Private by default.** Nobody can read a file, or even find out that it
  exists, unless it has been shared with them. Someone removed from a
  shared folder can't download anything from it more than 5 minutes later.
- **Always usable.** 99.9% of requests to the service succeed each month,
  and the desktop app works offline and catches up later.

## Before you read on

Write your own design first: requirements and scope cuts, the estimates
that decide something, the API and the data model, a diagram, and then the
hard parts, above all how files are split and stored, how two devices'
edits are both kept, and where contents and metadata live. Give it about
45 minutes, as in an interview (topic 1, Estimates and scaling basics,
suggests how to spend them). "Write a design" below starts a file with
this brief and a heading for each point a good answer covers.

The next pages give one worked answer. It is not the only good one: each
deep dive names the main alternatives and when each would win.
