# Health checks, monitoring and SLOs

## Health checks

Topic 1, Estimates and scaling basics, has the load balancer stop sending
traffic to a server that fails its health checks. What the check tests
decides whether it helps or hurts.

- **Liveness:** is the process running and not stuck? If not, restart
  it. Keep it shallow, answered by the process itself. As of December
  2026, Kubernetes' liveness probe restarts a container, and its
  documentation warns that a wrong one can cause cascading failures.
- **Readiness:** can this instance take traffic now? If not, take it out
  of rotation without restarting it, as while it starts and warms its
  caches, or drains its requests before shutting down.
- **Shallow, not deep.** A check that queries a shared database fails on
  every instance at once when the database stumbles, and the balancer
  removes the whole fleet: a partial outage becomes a total one. Check
  the instance's own resources, and leave dependency trouble to metrics
  and circuit breakers. As a backstop, some balancers fail open: as of
  December 2026, AWS's Application Load Balancer sends traffic to every
  target when all of them fail their checks.
- **Active and passive.** Active checks probe each instance on a
  schedule, so they notice a broken instance that gets no traffic.
  Passive checks watch real responses and eject an instance that keeps
  failing, so they catch faults the probe misses; as of December 2026,
  open-source NGINX and Envoy's outlier detection offer them. Use both.

## Monitoring

Watch the four golden signals from Google's SRE book: latency, traffic,
errors and saturation, how full the scarcest resource is. Track the
latency of errors apart from successes, since fast errors flatter the
average, and keep histograms to read percentiles from. Page a person for
symptoms users feel, such as errors and slow responses, and keep causes,
such as a busy CPU, on dashboards. Every page should need someone to act
now.

## SLIs, SLOs, SLAs and error budgets

- **SLI,** a service level indicator: a measured property of the
  service, best as good events over all events, such as the share of
  requests that succeed in under 400 ms.
- **SLO,** an objective: a target for an SLI over a window, such as 99.5%
  over 28 days.
- **SLA,** an agreement: a contract saying what happens, often a credit
  or refund, if the service falls below a stated level. Set it looser
  than the SLO, so you hear of trouble before it costs money.
- **Error budget:** 1 minus the SLO, the share of events allowed to be
  bad. While budget is left, ship; when it runs out, slow releases and
  spend the time on reliability. No SLO should be 100%: some failures
  can't be prevented, and the budget is what pays for change.

```text
 SLO: 99.5% of requests succeed in under 400 ms, over 28 days

 traffic                   50,000,000 requests in 28 days
 error budget              0.005 x 50,000,000       = 250,000 requests
 window in minutes         28 x 24 x 60             = 40,320
 requests a minute         50,000,000 / 40,320      = about 1,240
 as a full outage          0.005 x 40,320           = about 202 minutes
 bad deploy, 20% failing   1,240 x 45 min x 0.2     = about 11,160 requests
 share of budget used      11,160 / 250,000         = about 4.5%
 burn rate at 5% errors    0.05 / 0.005             = 10
 budget gone in            28 days / 10             = 2.8 days
```

The worked example assumes 50 million requests in the 28 days. Its
budget allows 250,000 bad requests, or about 202 minutes of total
outage. A deploy that fails 20% of requests for 45 minutes spends about
4.5% of it. The burn rate compares how fast the budget is going with the
pace that would use exactly all of it by the window's end: at 5% errors
it is 10, and the budget lasts under three days. Alert on the burn rate
over a long and a short window together, as Google's SRE workbook
recommends, so that a page means damage that is real and still
happening.

Dependencies cap what you can promise. A service that needs three
dependencies, each at 99.9% and failing independently, reaches at most
0.999^3, about 99.7%, unless it has fallbacks.

Sources: [Implementing health checks](https://builder.aws.com/content/3Ev53O39izHCtWLzp4XU6t8PC1O/implementing-health-checks),
[Kubernetes probes](https://kubernetes.io/docs/concepts/configuration/liveness-readiness-startup-probes/),
[ALB health checks](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/target-group-health-checks.html),
[NGINX upstream module](https://nginx.org/en/docs/http/ngx_http_upstream_module.html),
[Envoy outlier detection](https://www.envoyproxy.io/docs/envoy/latest/intro/arch_overview/upstream/outlier),
[Google SRE, monitoring](https://sre.google/sre-book/monitoring-distributed-systems/),
[Google SRE, SLOs](https://sre.google/sre-book/service-level-objectives/),
[Google SRE workbook, alerting on SLOs](https://sre.google/workbook/alerting-on-slos/).
