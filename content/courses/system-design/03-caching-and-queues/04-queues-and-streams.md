# Queues, streams and delivery

A queue lets a producer and a consumer work at different speeds and at
different times. The web request records the work and returns; workers do
it when they can. Bursts wait instead of failing, slow or flaky work such
as sending email is retried away from the user, and the producer keeps
going while consumers are down. The price is latency, "soon" instead of
"now", and a backlog to watch. For queues in front of language models, see
the AI engineering course's topic 15, System design for LLM apps.

A backlog is plain arithmetic. Assume confirmation jobs arrive at 3,000 a
second during a 10-minute sale, and the workers finish 2,000 a second:

```text
growth during the sale    3,000 - 2,000             = 1,000 jobs a second
backlog after 10 minutes  1,000 x 600 s             = 600,000 jobs
drain, 500 still arriving 600,000 / (2,000 - 500)   = 400 s, about 7 min
```

Alert on the age of the oldest message as well as the count: age says how
late the work is.

## Work queues and logs

```text
 work queue:  producer ──► [ m5 m4 m3 m2 m1 ] ──┬──► worker A
                                                └──► worker B
              each message goes to one worker and is deleted once acked

 log:         producer ──► [ 0 1 2 3 4 5 6 7 ]
                             │       │
                             │       └── search reads from offset 4
                             └────────── a new consumer replays from 0
              messages stay for the retention period, read or not
```

In the diagram's work queue, each message goes to one competing worker and
is deleted once acknowledged; in its log, messages stay in order for a
retention period and each consumer keeps its own position.

- **A work queue** suits jobs: send this receipt, resize this image. A
  message that isn't acknowledged comes back; one that keeps failing goes
  to a dead-letter queue after a set number of attempts. Order is loose
  once several workers compete. Examples: Amazon SQS, RabbitMQ's queues.
- **A log,** or stream, keeps messages whether or not anyone has read
  them. Each consumer group stores its own offset, so billing and search
  read the same events independently, and a group can rewind to replay.
  Order holds within a partition, so one account's events share a
  partition key. In a Kafka consumer group each partition goes to one
  consumer at a time, so partitions cap parallelism; Kafka 4.4's share
  groups let several consumers share a partition, acknowledging records
  one by one, at the cost of that per-partition order. A log wins when
  several systems need the same events, order per key matters, or state
  may need rebuilding. Examples: Kafka, Pulsar, Amazon Kinesis, RabbitMQ
  streams.

## Delivery guarantees

These say how many times a consumer processes each message the broker has
accepted, given that consumers crash and acknowledgements get lost:

- **At-most-once:** zero or one time. The consumer acknowledges, or
  commits its offset, before doing the work; a crash after that loses the
  message. It suits samples such as metrics, where a gap is cheap.
- **At-least-once:** one or more times. The consumer acknowledges after
  the work; a crash between the two brings the message back, so duplicates
  happen. As of December 2026, Kafka's documentation calls this its
  default; an SQS message received but not deleted within its visibility
  timeout (30 seconds unless configured otherwise) becomes visible again;
  and RabbitMQ requeues unacknowledged deliveries when a consumer's
  channel closes.
- **Exactly-once:** the effect happens once. No broker can promise that
  for a consumer whose work lands outside the broker: it can act, then
  crash before acknowledging. In practice "exactly-once" means
  at-least-once delivery plus idempotent processing (page 5).

Broker features called exactly-once have a narrower scope. As of December
2026, Kafka's idempotent producer, on by default in version 4.4 unless
other settings conflict, stops a producer's retries from writing
duplicates into the log, and its transactions make read-process-write
between Kafka topics exactly-once; the documentation says other
destinations need their own cooperation. An SQS FIFO queue drops a message
re-sent with the same deduplication ID within 5 minutes, yet AWS still
warns that a message can be received more than once. Either way, a
consumer that charges a card must still recognise a repeat.

Retrying failed work with backoff, and timeouts, belong to topic 4,
Consistency and reliability.

Sources: [Kafka 4.4 design](https://kafka.apache.org/44/design/design/),
[Kafka producer configs](https://kafka.apache.org/44/configuration/producer-configs/),
[KIP-932: Queues for Kafka](https://cwiki.apache.org/confluence/spaces/KAFKA/pages/255070434/KIP-932+Queues+for+Kafka),
[SQS visibility timeout](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/sqs-visibility-timeout.html),
[SQS exactly-once processing](https://docs.aws.amazon.com/AWSSimpleQueueService/latest/SQSDeveloperGuide/FIFO-queues-exactly-once-processing.html),
[RabbitMQ acknowledgements](https://www.rabbitmq.com/docs/confirms),
[RabbitMQ streams](https://www.rabbitmq.com/docs/streams).
