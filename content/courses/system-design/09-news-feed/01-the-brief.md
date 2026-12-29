# The brief

A fitness app lets people record runs, rides, swims and hikes on a phone
or a watch, and share each one as a post: a map of the route, the
distance, time and pace, a few photos and a caption. Followers give kudos
and comment. The home feed shows posts from the accounts a person
follows, best first, with a switch to show them newest first.

Today the feed is one SQL query that joins a person's follows to recent
posts and sorts the result. It times out for people who follow thousands
of accounts, and on Sunday mornings it slows the main database for every
other feature. You are asked to design a feed service that keeps up as
the app grows.

## Who uses it

- **People who post.** Most have a few dozen followers; the median is 40.
- **Big accounts:** professional athletes, clubs, brands and race
  organisers. About 5,000 of them have over 100,000 followers each, 1
  billion follows between them, and the largest has 12 million. They post
  about twice a day.
- **Readers,** on iOS, Android and the web, who open the feed several
  times a day, scroll, give kudos and comment.
- **Anyone protecting their privacy,** who deletes a post, makes it
  visible to "only me", or blocks an account.

## The scale (assumptions)

- 50 million accounts. 20 million people open the app on an average day,
  and 28 million in an average week.
- 5 million posts a day.
- Each account follows 150 others on average, and at most 5,000.
- Each daily user opens the feed 5 times a day and reads 3 pages of 20
  posts each time.
- In each region, the busiest hour, on Sunday mornings, carries 4 times
  that region's average hour of posts and reads.
- Two regions: North America, with 60% of users, and Europe, with 40%.
  Each account lives in one of them.

## The hard constraints

1. **Fast.** The first page of the feed in at most 200 ms at the 99th
   percentile, measured at the server, and each later page in 100 ms.
2. **Fresh.** A new post reaches the feeds of all its author's followers
   within 10 seconds, for 99% of a month's posts, including posts from
   the account with 12 million followers. No post is ever lost.
3. **Private.** Within 60 seconds of a post being deleted or made "only
   me", it is gone from every feed. Within 60 seconds of a block, the
   blocked person sees none of the blocker's posts.
4. **Stable.** Scrolling never shows the same post twice, and posts that
   arrive meanwhile never move the ones being read: they are offered at
   the top instead.
5. **Available.** At least 99.9% of a month's feed requests succeed,
   counted by requests, including while one zone or the fan-out pipeline
   is down.

## Before you read on

Design it yourself first: choose "Write a design" below to open a file
holding this brief, with a heading for each point a strong answer covers.
Allow about 45 minutes, as in an interview (topic 1, Estimates and
scaling basics, page 5), and write down the assumption behind every
number. Then compare your design with the worked answer, which is one
good answer among several. Hot keys and partitioning are in topic 2,
Data; caches, queues and the outbox in topic 3, Caching and queues; this
topic puts them together for a feed.
