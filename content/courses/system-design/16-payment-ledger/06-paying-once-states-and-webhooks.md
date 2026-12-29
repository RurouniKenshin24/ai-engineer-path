# Deep dive: paying once, states and webhooks

Topic 8, Limited-seat ticket sale, page 7, covers the two keys,
authorizing before capturing, declines and unknown outcomes. This page
adds what a marketplace changes.

## States, and who moves them

Each move is one conditional update on the state it leaves:

```text
 from              to                 what moves it
 pending           authorized         the provider approves: its reply,
                                      a webhook or the sweeper's lookup
 pending           declined           the provider declines
 pending           cancelling         any cancel; the sweeper at 15 min
 authorized        capturing          the capture worker
 authorized        captured           a capture we didn't start, as from
                                      the dashboard (page 7)
 authorized        cancelling         any cancel; the sweeper at 24 hours
                                      if no shop confirmed
 capturing         captured           the capture succeeds
 capturing         capture_failed     the provider refuses it at once
 cancelling        cancelled          the provider confirms the cancel
 cancelling        captured           a capture that won at the provider
 captured          capture_in_doubt   Adyen's CAPTURE_FAILED, days later
 capture_in_doubt  captured           a CAPTURE success dated after the
                                      failure, or with the reason
                                      "Transaction Recaptured" or
                                      "Transaction Auto-recaptured";
                                      or a person who sees it captured
 capture_in_doubt  capture_failed     a person, once Adyen won't capture
```

Only `capture_in_doubt` leads back. `authorized` is topic 8's `approved`;
`pending` covers its `sent` and `awaiting_fan`, which nothing here tells
apart. `capturing` is new, as a capture here can race a cancel:

```text
-- capture worker, once every shop has answered
UPDATE payments SET status = 'capturing', captured = 3400
 WHERE payment_id = 'pay-B77' AND status = 'authorized';
  -- 1 row: call the provider, key pay-B77-cap, amount 3400
  -- 0 rows: a cancel won, or this job is a redelivery; read the
  --   status and act on that

-- any cancel: one statement, whatever the state
UPDATE payments SET cancel_requested_at = now(),
       status = CASE WHEN status IN ('pending', 'authorized')
                     THEN 'cancelling' ELSE status END
 WHERE payment_id = 'pay-B77' RETURNING status;
  -- cancelling: cancel at the provider, key pay-B77-cancel
  -- capturing: the commit to captured sees the flag (page 5)
  -- captured: insert a full refund per shop now, with outbox rows
  -- capture_in_doubt: whichever way it ends sees the flag
```

A cancel that loses is still stored. Both statements lock the row, so
whichever comes second sees the other's work: the cancel finds `captured`
and inserts the refunds, or the commit to `captured` finds the flag and
does. Each refund's ID, such as `ref-B77-x812`, is its key, so a second
insert changes nothing. The capture's reply, its webhook and, at Stripe, a
lookup all try `capturing` to `captured`; the first to commit wins.
`capture_failed` reverses E1 if it was posted, and its outbox rows cancel
what is left of the hold, key `pay-B77-cancel`, and tell the order
service. With the flag set, that is all. Otherwise support asks the
buyer to pay again: a new payment, which the basket's unique key allows
(page 3).

That is safe only if the capture can't still happen. As of December 2026 a
Stripe card capture that succeeds is final; a refusal comes at once. Adyen
can reject a capture days after success, with CAPTURE_FAILED, and
re-captures technical failures itself within 10 days, sending a new CAPTURE.
So CAPTURE_FAILED makes the payment `capture_in_doubt`: E1 stands, the
release job skips it, and the basket stays taken. A CAPTURE success dated
after the failure, or with either recapture reason in the table, makes it
`captured` again, refunding if the cancel flag is set. If neither comes, a
person, once Adyen confirms it won't capture, moves it to `capture_failed`.

The providers' states map onto ours, as of December 2026:

```text
 ours              Stripe PaymentIntent      Adyen, webhook or reply
 pending           requires_action,          (none yet)
                   processing
 authorized        requires_capture          AUTHORISATION, success true
 declined          back to                   AUTHORISATION, success false
                   requires_payment_method
 capturing         capture call in flight    capture reply "received"
 captured          succeeded, final          CAPTURE, success true
 capture_in_doubt  (none)                    CAPTURE_FAILED, days later
 capture_failed    capture refused, as when  CAPTURE, success false; or a
                   an expired hold is        person, once Adyen won't
                   canceled                  capture
 cancelled         canceled                  CANCELLATION

 At both, a partial capture, 3400 of a 4000 hold, releases the rest.
```

## Webhooks are an inbox

The receiver checks each event's signature, stores its raw body in
`provider_events` and answers 2xx. The providers differ, as of December
2026:

```text
                  Stripe                        Adyen
 key for repeats  the event's ID                none; repeats share
                                                eventCode and pspReference
 repeats          one change can come as two    may differ; use the latest,
                  events, with two IDs          Adyen says
 delivery         retried up to 3 days; order   retried up to 30 days unless
                  not kept                      answered within 10 seconds
```

An exact repeat is answered and dropped. At Adyen the key adds a hash of
the body: a differing repeat is stored and applied, but one that reverses
an applied outcome goes to a person, as does any CAPTURE during a doubt
without that date or reason. A worker applies each event as a conditional
update on the state it leaves: one too early, such as CAPTURE_FAILED
before its CAPTURE, waits; one that fits no move is stored and ignored. A
capture we didn't start, as from the dashboard, is posted and flagged, and
an `authorized` one is moved to `captured` (page 7).

## The sweeper's rounds

Each minute the sweeper finishes in-between states. "Look up" means
Stripe's lookup; at Adyen, resend with the same key while Adyen keeps it,
then webhooks, then an alert (page 3).

```text
 state, and age             what the sweeper does
 pending, 15 minutes        look up; if the buyer never finished, set the
                            cancel flag and cancelling WHERE status =
                            'pending', so a late approval isn't undone
 authorized, 24 hours       a silent shop can't send: capture what the
                            others confirmed, or cancel if none did
 capturing, 2 minutes       retry with key pay-B77-cap; once the key may
                            be forgotten, look up instead
 cancelling, 2 minutes      retry the cancel with its key
 captured, cancel flagged   insert any missing full refunds
 capture_in_doubt, 10 days  page a person, who asks Adyen whether it
                            will still capture
 refund requested, 2 min    retry with its key; past the key's life, at
                            Stripe list the payment's refunds by our ID;
                            at Adyen wait for the refund webhook or the
                            report, and alert
 payout sending, 1 hour     same key until day 6 of 7, then ask the bank
                            (page 7)
```

## Refunds, bounded per shop

```text
UPDATE payment_shops SET refunded = refunded + 600
 WHERE payment_id = 'pay-B77' AND shop_id = 812
   AND refunded + 600 <= amount;
  -- 1 row: insert ref-B77-1 as requested, with an outbox row
  -- 0 rows: 409, more than shop 812's part
-- refund worker: send with key ref-B77-1; accepted: sent, post E4;
--   confirmed: succeeded
```

As of December 2026 the providers bound refunds by the whole payment only:
two €8.00 refunds on shop 455's €8.00 part would pass a €34.00 limit. A
refund can still fail later: Stripe says up to 30 days, Adyen a few days,
even after success. Then it becomes `failed`, a reversing entry undoes E4,
`refunded` drops by 600, and support contacts the buyer.

## Alternatives

Against the main alternatives:

```text
 alternative                   wins when               costs
 one payment per shop, each    shops confirm hours     several holds on the
 captured as its shop          apart                   buyer's statement,
 confirms                                              more provider calls
 several captures on one hold  the provider supports   most Stripe payments
 (Stripe multicapture, Adyen   it for the card         allow one capture;
 multiple partial captures)                            off by default at
                                                       Adyen
 charge at checkout, refund    page 1 allows charging  refunds keep the fee;
 what shops can't send         for items a shop can't  buyers see money go
                               send, and they rarely
                               fall short
 webhooks handled inline,      volumes are low and     a slow step misses
 with no inbox                 steady                  Adyen's 10 seconds
```

## What a staff-level interviewer adds

- **"A chargeback."** The provider debits the amount and a fee; post them
  against the shop's balance, which may go negative until later sales.
- **"Webhooks down for a day."** At Stripe, lookups keep payments moving;
  at Adyen, events wait in its retries. Either backlog lands mostly as
  no-ops.

Sources: [Stripe, PaymentIntent lifecycle](https://docs.stripe.com/payments/paymentintents/lifecycle),
[Stripe, webhooks](https://docs.stripe.com/webhooks),
[Stripe, place a hold](https://docs.stripe.com/payments/place-a-hold-on-a-payment-method),
[Stripe, refunds](https://docs.stripe.com/refunds),
[Adyen, capture](https://docs.adyen.com/online-payments/capture),
[Adyen, capture failure reasons](https://docs.adyen.com/online-payments/capture/failure-reasons),
[Adyen, refund](https://docs.adyen.com/online-payments/refund),
[Adyen, handle webhook events](https://docs.adyen.com/development-resources/webhooks/handle-webhook-events),
[Adyen, webhook retries](https://docs.adyen.com/development-resources/webhooks/troubleshoot).
