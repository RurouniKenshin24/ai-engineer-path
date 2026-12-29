# Mei-Lin Varga

Site Reliability Engineer · meilin.varga@example.invalid · Raleigh, NC

Site reliability engineer with six years of experience running Kubernetes platforms for
telecom and hosting companies, most of it on Google Cloud. Comfortable owning reliability end
to end: SLOs, alerting, incident response and the code that makes the next incident smaller.

## Experience

### Senior Site Reliability Engineer, Mosswick Telecom (2022–present)

- Run 14 GKE clusters serving the customer portal and billing APIs for 3 million subscribers;
  availability has been above 99.95% for eight consecutive quarters.
- Defined SLOs with six product teams and replaced 400 noisy alerts with 35 SLO burn-rate
  alerts in Prometheus and Alertmanager, cutting pages per week from 60 to 9.
- Incident commander on the primary on-call rota; ran 40 blameless postmortems and tracked
  their follow-up actions to closure.
- Manage all GCP infrastructure in Terraform, with plans reviewed in pull requests and
  applied from CI.
- Wrote a Go service that drains and replaces unhealthy nodes, used in every cluster.

### Site Reliability Engineer, Quarrystone Hosting (2019–2022)

- Migrated 200 customer sites from VMs to Kubernetes with zero unplanned downtime.
- Built Grafana dashboards and runbooks for the support team.
- Wrote Python tooling for certificate renewal and capacity reports.
- Ran quarterly game days that tested failover between the two data centres.

### Systems Engineer, Quarrystone Hosting (2018–2019)

- Administered Linux servers and the MySQL fleet for shared hosting.

## Selected projects

- **Cluster upgrades without fear.** Our GKE upgrades used to take a weekend and a change
  freeze. I wrote the upgrade playbook, added pre-flight checks for deprecated APIs and pod
  disruption budgets, and moved upgrades to weekday mornings with one engineer watching.
  The last six upgrades needed no rollback.
- **Paging that people trust.** With the product teams I mapped every alert to a user-facing
  symptom or deleted it. Each SLO now has a dashboard, an owner and a runbook, and new
  services get the same alerts from a shared Helm chart.
- **Cost review.** Found that a third of our node capacity sat idle at night; tuned the
  cluster autoscaler and moved batch jobs to spot nodes, saving about $18,000 a month.

## Talks and writing

- "Fewer pages, better sleep", a talk on SLO burn-rate alerts at a regional DevOps meetup, 2024.
- Internal guide to running a blameless postmortem, used by all engineering teams at Mosswick.

## Skills

Kubernetes (GKE), Prometheus, Alertmanager, Grafana, Terraform, Google Cloud, Go, Python,
Linux, MySQL, Helm, Argo CD, incident management

## Education

BSc Computer Engineering, Garnet Ridge University, 2018
