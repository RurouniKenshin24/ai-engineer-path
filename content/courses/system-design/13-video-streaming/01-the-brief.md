# The brief

Your company runs a video platform for amateur sports clubs across
Europe: football, hockey, handball, rugby. A volunteer films a match on a
phone or a cheap club camera and uploads it after the final whistle.
Players, families and fans watch it that evening or later in the week,
mostly on their phones. Short clips of goals and saves travel further, and
now and then one spreads far beyond the club.

You are asked to design the video side of the platform: getting uploads
in, turning them into something every device can play, and delivering it.

## Who uses it

- **Club volunteers** upload full match recordings and short clips from
  the app or the website, often over clubhouse Wi-Fi or a phone's 4G,
  which drops. A match file is several gigabytes.
- **Viewers** watch on phones, browsers and smart TVs, on a train's Wi-Fi
  as often as on home broadband. Most live in Europe; some are relatives
  much further away.
- **Clubs and their sponsors** follow view counts. Each club sends its
  local sponsors a monthly report, and some deals pay per view.
- **Club admins** remove videos, for example when a parent objects.

Last season the platform used one CDN. When it failed on a cup weekend,
nothing played for 40 minutes. Clubs also complained that some of
Saturday's matches appeared only on Monday.

## The scale

Treat these as given: they are this brief's assumptions.

- 25,000 clubs upload 40,000 match recordings a week, averaging 100
  minutes, filmed at 1080p and about 10 Mbit/s, so about 7.5 GB each. They
  also upload 150,000 clips a week of about a minute each.
- Saturday is the busiest day: 16,000 matches finish uploading between
  16:00 and 22:00 Central European Time.
- Viewers watch 15 million hours a month. At the busiest time, Sunday
  evening, 100,000 streams play at once. A typical match draws a few dozen
  viewers, mostly in its first three days; last season one clip drew
  300,000 views in its first hour.

## The hard constraints

- **An upload is never lost.** Once the app says a video is uploaded,
  losing a data-centre zone, or even a whole cloud region, must not lose
  it.
- **Watchable within 15 minutes.** A match plays, at least at one
  quality, within 15 minutes of its upload finishing, even on a Saturday
  evening. The other qualities may follow within hours.
- **Starts fast, rarely stalls.** On a phone connection of 3 Mbit/s,
  playback starts within 2 seconds in 9 plays out of 10, and stalls for
  under 1% of watch time.
- **Keeps playing.** Losing a zone, a region or a CDN must not stop
  videos from playing.
- **Each view counts once.** A view means at least 10 seconds watched.
  The count under a video may lag by a few minutes, but the sponsors'
  monthly report must never count a view twice.

## Before you read on

Write your own design first: your requirements and scope cuts, the few
estimates that decide something, the API and the data model, a diagram,
and then the hard parts, above all how an upload becomes a set of
qualities and how those reach a phone on a train. Give it about 45
minutes, as in an interview (topic 1, Estimates and scaling basics,
suggests how to spend them). "Write a design" below starts a file with
this brief and a heading for each point a good answer covers.

The next pages give one worked answer. It is not the only good one: each
deep dive names the main alternatives and when each would win.
