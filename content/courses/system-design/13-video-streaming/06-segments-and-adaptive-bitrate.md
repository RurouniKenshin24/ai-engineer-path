# Deep dive: segments and adaptive bitrate

## Playlists and segments

HLS (RFC 8216, Informational, August 2017) has two kinds of playlist.
The top-level one (RFC 8216's master playlist, Apple's multivariant
playlist) lists one variant per rung with its peak bitrate; each rung's
media playlist lists its segments. MPEG-DASH (ISO/IEC 23009-1) says the
same in an XML manifest, the MPD. Both can point at one set of
fragmented MP4 segments in the CMAF format, which AWS notes means
storing "only one set of video and audio files" (as of December 2026).
Apple devices play HLS; Google's ExoPlayer on Android plays both, as do
browsers with hls.js or dash.js (as of December 2026).

```text
p2/main.m3u8, simplified: Apple also requires CODECS,
AVERAGE-BANDWIDTH and FRAME-RATE on each variant
#EXTM3U
#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="aud",NAME="Main",URI="a.m3u8"
#EXT-X-STREAM-INF:BANDWIDTH=1150000,RESOLUTION=768x432,AUDIO="aud"
r3.m3u8
#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=960x540,AUDIO="aud"
r4.m3u8
                            ... one entry for each rung and CDN (page 7)
p2/r3.m3u8
#EXTM3U
#EXT-X-VERSION:6
#EXT-X-PLAYLIST-TYPE:VOD
#EXT-X-TARGETDURATION:4
#EXT-X-MAP:URI="../r3/g1-c001-a1/init.mp4"
#EXTINF:4.000,
../r3/g1-c001-a1/s0001.m4s
                                         ... 1,500 segments in all
#EXT-X-ENDLIST
```

Every rung has a keyframe every 2 seconds at the same timestamps, and
each segment starts on one, so segment 37 of every rung covers the same
4 seconds. Players line rungs up by time, not by segment number, as RFC
8216 requires; aligned boundaries mean a switch at a boundary need not
fetch any seconds twice.

Players read the multivariant playlist when they start, and every file
is cached for a year, so nothing is edited in place. When the other
rungs are ready, the packager writes `p2` beside `p1`, the API hands out
`p2`, and players already on `p1` finish on it.

## Four seconds, not six

Apple's specification says "Target durations SHOULD be 6 seconds". We
take 4, for start-up. Assume the edge is 30 ms away, a miss through the
shield to the store takes 0.3 s, with S3's first byte at "roughly
100–200 milliseconds" (as of December 2026), and the
API call and DNS take 0.15 s:

```text
first segment, rung 3     4 s x (730 + 128) kbit/s         = 3.4 Mbit
its download at 3 Mbit/s  3.4 / 3                          = 1.14 s
its request, on a miss    edge, shield, store              = 0.3 s
connecting to the edge    3 round trips x 30 ms            = 0.09 s
warm start, rung 3        1.14 + 0.3 + 0.09                = about 1.5 s
cold, waits before it     3 files x 0.3 + API 0.15         = 1.05 s
cold start, rung 3        1.53 + 1.05                      = about 2.6 s
cold start, rung 2        4 x 493 / 3,000 + 0.39 + 1.05    = about 2.1 s
cold start, rung 1        4 x 273 / 3,000 + 0.39 + 1.05    = about 1.8 s
6-second segments, warm   1.72 + 0.3 + 0.09                = about 2.1 s
```

The app fetches the playlists and init segment while a video's card is
on screen, so a tap waits for one segment, 1.9 s even at rung 3's peak.
A play with nothing fetched ahead (a shared link, a browser, a TV) also
waits for the API, two playlists and the tiny init segment, so it starts
on rung 1, then climbs: such plays get a multivariant playlist listing
rung 1 first, where Apple's players and hls.js start (as of December
2026). With keyframes every 2 seconds either way, shorter segments cost
only requests: 50,000 a second at the peak, not 33,000.

## Choosing a rung

RFC 8216 leaves the choice to the player. Three families:

- **Throughput-based:** estimate bandwidth from recent downloads. hls.js
  stays on a rung while it needs under 95% of the estimate and climbs
  only under 70% (its defaults, as of December 2026).
- **Buffer-based:** choose from how full the buffer is. A 2014 Stanford
  and Netflix paper reported 20% fewer rebuffers at the same video rate.
- **Both:** dash.js switches between a throughput rule and a buffer rule
  by buffer level.

Our player uses throughput until 10 seconds are buffered, then the
buffer, filling up to 30 seconds ahead. One more rule keeps stalls rare:
if a segment can't arrive before the buffer runs out, the player
abandons it and fetches the same seconds from a lower rung. hls.js calls
this an emergency switch down; dash.js has an abandon-requests rule
(both as of December 2026). Say the link falls to 0.4 Mbit/s while rung
4 plays, 10 seconds ahead:

```text
rung 4's segment, kept    4 s x 2,128 kbit/s / 400      = 21 s: a stall
abandoned after 2 s       rung 1: 4 s x 273 / 400       = 2.7 s
buffer when it lands      10 - 2 - 2.7                  = 5.3 s, no stall
```

Rung 1 with its audio, 273 kbit/s, then keeps up. So with a few seconds
buffered, only a link below 273 kbit/s for longer than the buffer stalls
a play, and page 2 leaves those out; the wait before the first frame
counts as start-up.

## Staff-level follow-ups

- **Measuring:** players report start-up, stalls and switches by CDN and
  network.
- **Scrubbing:** RFC 8216's I-frame playlists "can be used for trick
  play", showing frames as the viewer drags.

Sources: [RFC 8216, HTTP Live Streaming](https://www.rfc-editor.org/rfc/rfc8216.html),
[Apple HLS authoring specification](https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices),
[MediaConvert, choosing output groups](https://docs.aws.amazon.com/mediaconvert/latest/ug/choosing-your-streaming-output-groups.html),
[DASH-IF interoperability points](https://dashif.org/guidelines/iop-v5/),
[Amazon S3 performance](https://docs.aws.amazon.com/AmazonS3/latest/userguide/optimizing-performance.html),
[hls.js API](https://github.com/video-dev/hls.js/blob/master/docs/API.md),
[Huang and others, 2014](https://arxiv.org/abs/1401.2209),
[dash.js ABR settings](https://dashif.org/dash.js/pages/usage/abr/settings.html),
[ExoPlayer supported formats](https://developer.android.com/media/media3/exoplayer/supported-formats).
