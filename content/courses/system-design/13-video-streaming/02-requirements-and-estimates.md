# Requirements and estimates

Turn the brief into requirements you can check, and say what you leave
out, so the interviewer can object early.

## Functional requirements

1. Club staff upload matches and clips from the app or the website, up to
   4 hours and 25 GB a file (our limits). An upload resumes after a
   dropped connection.
2. A video plays at one quality within 15 minutes of its upload finishing,
   and later at every quality of the ladder (page 5).
3. Anyone plays a public video on a phone, a browser or a TV, at a quality
   that follows the connection.
4. A club admin removes a video, and new plays stop at once.
5. Each video shows its views; each club gets monthly views per video.

## Non-functional requirements

- **Uploads:** stored in at least three zones before the app or website
  says "uploaded". For a region's loss we relax the brief: both show
  "keep your file" until the source has a copy in a second region,
  usually seconds later, and a club that deletes it sooner can lose the
  video. The stricter choice says "uploaded" only then (page 4).
- **First quality:** within 15 minutes, even with a zone down. Not with a
  region down: videos from its last minutes are encoded again or uploaded
  again (page 4). All qualities within 3 hours on a Saturday is a goal,
  not a promise: it rests on spare capacity bought by the hour (page 5).
- **Playback:** 99.95% of play attempts start each month, counted in plays
  rather than time (topic 4, Consistency and reliability, covers error
  budgets). Start-up as page 1 says. The stall target applies while the
  link stays above 273 kbit/s, the lowest rung with its audio: below
  that, no ladder helps. All of it holds with a zone or a CDN lost. A
  lost region slows starts for a few minutes and breaks videos from its
  last minutes until rebuilt: inside the month's budget unless a viral
  clip is among them (page 7).
- **Views:** the public count may be minutes behind; the monthly report
  counts each view once, and players resend events they couldn't send.

## Scope cuts

- **Live streaming** of matches needs another pipeline: real-time
  encoding and playlists that grow every few seconds.
- **DRM:** these videos are free to watch. Paid content would add
  encrypted segments and licence servers.
- **Recommendations, search, comments and ads.**
- **Members-only videos** for youth teams: page 7 sketches them.

## Estimates

Only the numbers that decide something (topic 1, Estimates and scaling
basics, covers the method):

```text
uploads, Saturday peak  16,000 x 7.5 GB / 21,600 s   = 5.6 GB/s, 44 Gbit/s
video to encode, peak   16,000 x 6,000 s / 21,600 s  = 4,444 s a second
renditions per match    6,000 s x 15.67 Mbit/s / 8   = 11.75 GB
clips a week            150,000 x 60 s x 25.67 / 8   = 29 TB
storage a week          40,000 x 19.25 GB + 29 TB    = about 800 TB
storage a year          800 TB x 52 x 2 regions      = about 83 PB
edge traffic, peak      100,000 x 2 Mbit/s           = 200 Gbit/s
edge traffic, a month   15 M h x 3,600 s x 2 Mbit/s  = 13.5 PB
segment requests, peak  100,000 x 2 files / 4 s      = 50,000 a second
view events, at most    100,000 streams / 10 s       = 10,000 a second
```

The table rests on these assumptions: page 5's ladder totals 15.67
Mbit/s of video and audio, so a stored second costs 25.67 Mbit with the
10 Mbit/s source; viewers receive 2 Mbit/s on average, phones on middle
rungs and TVs near the top; segments last 4 seconds, with audio in files
of its own; and a stream sends a view event 10 seconds in.

What each number decides:

- **44 Gbit/s of uploads** go straight to an object store, never through
  our servers.
- **4,444 seconds of video a second** need about 35,000 vCPUs on a
  Saturday evening and about 4,000 on average (page 5): capacity is
  rented by the hour, not owned.
- **83 PB a year** in two regions make storage the largest bill: keep
  sources cheaply, prune qualities nobody watches, or copy only sources
  and popular renditions and encode the rest again after a region loss.
- **200 Gbit/s** at the peak calls for a CDN; what matters is how little
  of it reaches the origin (page 7).
- **50,000 requests and 10,000 events a second** are small for a CDN and
  an event pipeline.
