# The brief

Your company is building a messaging app for phones. It is aimed at
countries where many people own a low-cost phone, buy mobile data in small
bundles, and lose signal often: on a bus, in a lift, at the edge of town.
People use it instead of text messages, with family and friends, and in
groups for a class, a street or a football club. Every chat is end-to-end
encrypted.

You are asked to design the backend that carries the messages.

## Who uses it

- **People** chat one to one and in groups of up to 1,000 members. They
  send text, photos, voice notes, videos and documents, and watch the
  ticks that show a message delivered and read.
- **Their devices.** Every account has one phone and may link up to five
  more devices, such as a laptop or a web browser. Linked devices must
  keep working while the phone is switched off.
- **Their contacts** see whether they are online or when they were last
  seen, and when they are typing, unless privacy settings hide it.

## The scale

These are the brief's assumptions.

- 120 million people use the app each day, with 1.4 devices each on
  average, and each sends 25 messages a day.
- 70% of messages are one to one. Of the rest, 8 in 9 go to groups of up
  to 50 members and reach 7 other members on average; 1 in 9 go to bigger
  groups and reach 200 other members on average.
- The busiest evening hour runs at 3 times the average rate. On New
  Year's Eve, sends reach 10 times the average for a few minutes.
- Up to 30 million devices hold a connection at once in the busiest hour.
- 1 message in 10 carries a file: 250 KB on average once compressed, never
  more than 100 MB.
- Users in many countries are served from three regions.

## The hard constraints

- **A sent message is never lost.** Once the sender's app shows a message
  as sent, it must reach every device of every recipient, even a phone
  that stays off for up to 21 days. No device may show a message twice.
- **One order per conversation.** Everyone in a chat sees its messages in
  the same order, and a sender's own messages never change places.
- **Fast when both ends are online:** under 1 second at the 99th
  percentile to a connected recipient in the same region.
- **The servers never see content.** Messages and files are encrypted on
  the sender's device and decrypted only on the recipients'. Servers hold
  ciphertext and routing data, and delete a message once every device has
  it.
- **Data costs money.** Users pay for every megabyte: no background
  chatter, and no downloads nobody asked for.
- **Messaging stays up** in 99.99% of the minutes in each month.

## Before you read on

Write your own design first: requirements and scope cuts, the estimates
that change a decision, the API and the data model, and a diagram. Then
the hard parts: how a message reaches a phone that is connected, and one
that isn't; how every device agrees on the order; and how receipts,
presence, files, linked devices, big groups and end-to-end encryption
shape the design. Give it about 45 minutes, as in an interview (topic 1,
Estimates and scaling basics, suggests how to spend them). "Write a
design" below starts a file with this brief and a heading for each point
a good answer covers.

The pages that follow give one worked answer, not the only good one: each
deep dive names the main alternatives and when each would win.
