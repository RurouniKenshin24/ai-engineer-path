# Deep dive: transcoding into a ladder

## The ladder

A ladder is the set of qualities, or rungs, that a player switches
between. The bitrates below are an example: six of the nine rows of the
example ladder in Apple's HLS authoring specification (as of December
2026), all H.264.

```text
rung  resolution   video kbit/s
1     416x234           145
2     640x360           365
3     768x432           730     the fast lane's rung; the app's start on 4G
4     960x540         2,000
5     1280x720        4,500
6     1920x1080       7,800
      all six        15,540     plus one audio track at 128 kbit/s
```

Two rules hold for any ladder. Never encode above the source: upscaling
"would add bandwidth without adding video quality", in AWS's words. Put
keyframes every 2 seconds, as Apple recommends, at the same timestamps
in every rung (page 6 says why).

A fixed ladder wastes bits on easy videos and starves hard ones, so
per-title encoding fits it to each video. MediaConvert's automated ABR
"chooses the right number of renditions and the resolution for each,
based on the input video" (both AWS quotes as of December 2026); Netflix
wrote in 2023 that it tunes encodes "depending on the complexity of the
content". Measure quality with VMAF.

## Chunks and lanes

One 16-vCPU machine would take 6,000 s × 10 / 16 = 3,750 s for a match,
and losing it would lose everything. So the probe cuts the timeline into
60-second chunks, a multiple of the 4-second segment; each task reads
its chunk's byte range from the keyframe before it. Two lanes:

- **Fast:** rung 3, about 1 vCPU-second per second of video: 30 seconds
  a chunk on 2 vCPUs. One more task encodes the whole file's audio, in
  seconds and with no gaps at chunk joins.
- **Ladder:** the other five rungs from one decode, about 9 vCPU-seconds
  per second: 68 seconds a chunk on 8 vCPUs.

Both costs are assumptions for H.264, right in order of magnitude only.

```text
video arriving, Saturday   16,000 x 6,000 s / 21,600 s   = 4,444 s per s
fast lane, keeping pace    4,444 x 1 vCPU-s              = 4,444 vCPUs
fast lane, a zone down     4,444 / 0.8 busy x 3/2 zones  = about 8,300
ladder work arriving       4,444 x 9 vCPU-s              = 40,000 a second
ladder, 3 hours behind     40,000 / 1.5                  = about 27,000
a week's matches, average  40,000 x 60,000 vCPU-s / 604,800 = about 4,000
```

The fast lane runs on on-demand machines in three zones, sized so two
carry the peak, and serves fast tasks first. The ladder runs on cheaper
spot machines, which can be taken back. Work arrives 1.5 times as fast
as 27,000 vCPUs finish it, so by 22:00 the last match waits three hours.

With the assumed costs above, the 15 minutes hold with one of each
failure:

```text
normal path          probe, 30 s of encoding, package     about 1 min
a lost complete      the sweeper's check (page 3)         + 6 min at most
a dead worker        redelivered after its 3-min lease    + 4 min
a database failover  a standby takes over, assumed        + 1 min
one of each                                               about 12 min
```

## When it fails

- **A machine dies:** its leases expire and the chunks run again. AWS
  warns two minutes before taking a spot instance back, "on a best effort
  basis" (as of December 2026); a warned worker hands its task back,
  which gets an extra attempt.
- **A file breaks the encoder:** after 3 attempts at a fast-lane task the
  video is `failed` and the club is told. A failed ladder task leaves it
  playable at rung 3 and alerts an operator.
- **Spot runs short:** the ladder slows or borrows on-demand machines.
- **Quotas:** AWS counts On-Demand and Spot vCPUs as separate quotas per
  region (as of December 2026). Each region needs about 8,300 On-Demand,
  plus what the ladder borrows, and 27,000 Spot.

Managed services, such as AWS Elemental MediaConvert or Google Cloud's
Transcoder API, win for a small team or a spiky volume. An own FFmpeg
fleet wins at 4,000 vCPUs on average, with spot prices.

## Staff-level follow-ups

- **Cost:** lifecycle rules, set in both regions as they aren't
  replicated, move sources to S3 Standard-IA after 30 days, still read
  in milliseconds (as of December 2026), and expire old versions. After
  90 days unwatched, delete every version of rungs 5 and 6, 78% of a match's
  rendition bytes: pruning publishes rungs 1 to 4 under a new `gen`
  (page 4), and a later view requeues the top two.
- **A new codec:** AV1 gives "higher quality at a much lower bit rate"
  for far more compute, and many phones lack hardware decoders (Meta,
  February 2023). Meta runs a second encoding stage only once a video's
  projected watch time passes a threshold.

Sources: [Apple HLS authoring specification](https://developer.apple.com/documentation/http-live-streaming/hls-authoring-specification-for-apple-devices),
[MediaConvert automated ABR](https://docs.aws.amazon.com/mediaconvert/latest/ug/auto-abr.html),
[Netflix Research, dynamically optimized encoding](https://research.netflix.com/publication/all-of-netflixs-hdr-video-streaming-is-now-dynamically-optimized),
[VMAF](https://github.com/Netflix/vmaf),
[EC2 Spot interruption notices](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/spot-instance-termination-notices.html),
[EC2 instance quotas](https://docs.aws.amazon.com/ec2/latest/instancetypes/ec2-instance-quotas.html),
[Amazon S3 storage classes](https://docs.aws.amazon.com/AmazonS3/latest/userguide/storage-class-intro.html),
[What S3 replicates](https://docs.aws.amazon.com/AmazonS3/latest/userguide/replication-what-is-isnot-replicated.html),
[Google Cloud Transcoder API](https://docs.cloud.google.com/transcoder/docs/concepts/overview),
[FFmpeg](https://ffmpeg.org/documentation.html),
[Meta, AV1 in Reels](https://engineering.fb.com/2023/02/21/video-engineering/av1-codec-facebook-instagram-reels/).
