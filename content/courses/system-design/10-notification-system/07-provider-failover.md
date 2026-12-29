# Deep dive: provider failover

## What can fail over

- **SMS:** two providers. A carries 70% of texts and B 30%, each from its
  own registered sender numbers at an agreed 300 a second: alone, above the
  130 peak; together, room for a push outage.
- **Email:** two providers, each carrying half of all email, campaigns
  included, so both have a sending history at full scale. The peak is 278
  ordinary + 556 campaign + 333 disruption = about 1,170 a second, so each
  account's agreed rate is at least 700: its half, or everything but
  campaigns (611) when the other fails.
- **Push:** APNs for Apple devices and FCM for Android have no second
  provider. The fallback is another channel: a code or an alert goes by SMS
  to customers with a number, else by email. In a storm that adds up to 233
  texts a second, plus codes taken by push (assumed at most 21): about 380
  with the 130, for at most $2,300.

The router paces each provider account with a token bucket (topic 4,
Consistency and reliability) set below its agreed rate; excess waits in the
lanes, bulk first. It keeps one row per route:

```text
 routes    provider   country   weight   breaker (closed, open, half_open)
           opened_at   version
 UPDATE routes SET breaker = 'half_open', weight = 0.1, version = version + 1
  WHERE provider = 'sms_a' AND country = 'GB' AND version = 12
 -- 0 rows: another router moved it first: reread and follow its state
```

## Detecting a failure

- **Calls, per message:** a critical send that times out or gets a
  retryable error goes to the other provider at once, without waiting for a
  fleet-wide decision.
- **Calls, per route:** a circuit breaker for each provider and destination
  country opens when at least half of the last 10 seconds' calls fail, with
  at least 20 calls; an SMS provider can fail for one country's carriers
  and not another's. After 30 seconds a trial call tests it, and weight
  returns in steps (10%, 30%, 70%), damping a flapping provider.
- **Receipts:** a provider can accept texts while a carrier route drops
  them. Compare each route's share of texts confirmed delivered within 2
  minutes with the same hour last week; assume 95% is normal, and below 80%
  for 5 minutes, shift its weight to the other provider and page. Until
  then, a code asked for again within 2 minutes goes by the other provider.

```text
       sender        router          SMS A               SMS B
 1     code d77 ───► A, 70% of UK
 2     send ─────────────────────────► no answer in 1.5 s
 3     d77 is unknown and a code: attempt 2 on B
 4     send ──────────────────────────────────────────────► accepted
 5                   UK calls to A failing: breaker opens, UK → B
 6                   30 s later a trial text on A succeeds: 10% back
```

The sequence shows one code failing over after A's timeout, then the
breaker moving all UK texts to B and later easing A back.

## What doesn't fail over by itself

- **Opt-outs and suppressions.** A STOP sent to A's number stays with A: as
  of December 2026, Twilio refuses later sends from that sender with error
  21610, but B never hears of it. Amazon SES's suppression list covers one
  AWS account in one region. So the service keeps its own lists, fed by
  both providers' webhooks, and checks them before every send.
- **Sender identity.** B's numbers must be registered before the outage,
  not during it: in the US, for example, applications texting from ordinary
  10-digit numbers must register for A2P 10DLC (as of December 2026).
- **Mail reputation.** As of December 2026, Amazon SES warns that mailbox
  providers may throttle a sudden surge from one IP address. B's doubled
  transactional mail may be deferred, so campaigns wait for A.

An unknown attempt's duplicate carries the same code, so either text works.

```text
 constraint 5: codes and alerts keep flowing when one provider fails
 SMS A down          each code fails over in about 2.6 s (page 4);
                     the breaker opens within about 10 s, then 1.1 s
 SMS A drops texts   receipts catch it in about 7 min (2 + 5); a code
                     asked for again meanwhile goes by B
 email A down        B takes 611 a second, within its agreed 700
 APNs or FCM down    SMS, else email: in a storm about 380 texts a
                     second, 266 on A and 114 on B, each within 300
 shard fails over    that shard's customers wait up to 30 s (page 4)
 region lost         outside the constraint (page 2)
```

## What a staff-level interviewer adds

- **"Texts cost $10 million a year."** Where both providers are healthy,
  route by price per country; move sign-in to app prompts or passkeys, and
  keep texts as the fallback.
- **"A whole region fails."** The standby region takes over in about 15
  minutes (assumed), with breakers starting afresh; page 2 sets this
  outside every constraint.
- **"How do you know failover works?"** Force it: a monthly drill turns A
  off, and a small share of traffic always takes each path.

Sources: [Twilio error 21610](https://www.twilio.com/docs/api/errors/21610),
[Amazon SES account-level suppression list](https://docs.aws.amazon.com/ses/latest/dg/sending-email-suppression-list.html),
[Twilio, A2P 10DLC](https://www.twilio.com/docs/messaging/compliance/a2p-10dlc),
[Amazon SES, warming up dedicated IP addresses](https://docs.aws.amazon.com/ses/latest/dg/dedicated-ip-warming.html).
