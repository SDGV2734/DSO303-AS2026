# USMS observability plan

## Service and incident model

Transcript delivery begins with a successful upload to the restricted prefix. The notifier reads object metadata, emits a notification record and hands off to future delivery. Separate the upload, notification and recipient outcomes because an accepted upload can coexist with downstream failure. Use a request correlation ID across the application logs and the trace, and compare intake with deliverable outcomes in bounded CloudWatch series.

**Six hours without delivery.** An alarm over expected notification volume catches this class of incident. The silence alarm treats absence as breaching, so three quiet five-minute periods produce an actionable signal once enough data normally arrives that absence has meaning. Add a scheduled synthetic delivery for times with naturally sparse demand, then alarm on its last successful completion. Logs are retrospective evidence and tracing covers a sample of requests that actually start. Neither gives a reliable signal if the pipeline produces no events.

**Unknown failing stage.** Trace a slow or failed sampled request through the upload entry point, S3 metadata call, renderer and downstream delivery component. Each span records duration and result. Use same-request correlation in logs for failures absent from the sample. Metrics can tell responders that delay increased at a stage, but cannot give the order of operations on a specific request.

**Audit of a historical download.** Write an append-only audit record for authorized download attempts and the policy outcome. For the S3 data-plane record, evaluate CloudTrail data events on the transcript bucket and verify that the access path records an identity or correlation reference meaningful to the audit team. A restricted application audit stream can resolve that reference. Metrics discard individual events, and sampled traces can miss the request or expire.

**Monitoring exceeds application cost.** Use billing data grouped by service and usage type to attribute spend to logs ingestion, storage and scans, custom metric identities, and traces recorded or scanned. Volume metrics help correlate each cost with event rate. Logs and traces are essential to diagnose incidents but add spend when collected without a scope or retention policy.

## Log taxonomy and access

| Group | Retention | Rationale |
| --- | --- | --- |
| `/usms/audit/transcript-access` | 365 days initially | Covers a full academic year including retrospective access queries. Confirm the institutional policy and legal hold process before deployment. Read access belongs to the designated audit team and time-limited incident responders. |
| `/usms/central/application` | 30 days | The lab default covers a month-end investigation cycle. Store structured events, severity, bounded faculty, stage and correlation identifiers. |
| `/usms/ecs/enrolment` | 30 days | Aligns service and central investigation windows during registration and monthly review. |
| `/aws/lambda/usms-transcript-notifier` | 14 days | The lab's shorter runtime window covers incident review and two weekly releases. Use central events for durable outcomes and alert counters. |
| `/usms/debug/transcript-renderer` | 7 days | The shortest proposed window supports on-call debugging during a weekly rotation. Enable verbose collection for specific incidents and redact payloads before emission. |

Use separate write and read roles. Store minimal access identifiers in the audit stream and avoid raw transcript data in telemetry. Restrict retention changes and deletion permissions on the audit group. Forecast typical and peak ingest using a week of measured bytes and event counts, including registration peaks, before finalizing the retention budget.

## Service-level indicators and alarm policy

| Indicator | Proposed target and basis | Operational use |
| --- | --- | --- |
| Delivery success | 99.9% of accepted transcript requests reach a successful downstream delivery within 15 minutes over 30 days. The time budget follows the lab silence window. Confirm with the registrar and a production-like test. | Page when the success-rate error budget burns quickly and the volume is sufficient. Page on missed synthetic deliveries during quiet periods. |
| Notification latency | 95% of accepted uploads log a notification within 2 seconds over 30 days. The timing follows the lab's threshold, and the percentile is an initial planning target. | Graph the percentile for trends. Use the lab's Maximum alarm as a separate operational ticket once real traffic shows the sensitivity is acceptable. |
| Delivery correctness | 99.95% of successful deliveries contain the expected transcript version, using a monthly reconciliation sample. The initial objective reflects the expected impact of sending the wrong version. | Graph and review weekly. A reconciliation sample is delayed and its denominator may be small, so it supports prioritization and audit decisions without paging on an unstable estimate. |

`usms-transcript-lag-high` uses Maximum >2 seconds for two of three one-minute periods with `notBreaching` gaps. This suppresses a page based only on natural quiet periods and one isolated delay. `usms-notify-silence` uses Sum <1 for three five-minute periods with `breaching` gaps. It addresses the six-hour outage. A latency threshold only sees finite values supplied by successful emission. `usms-transcript-pipeline-down` combines the two child states with OR and inherits their behavior through the rule. The composite has no independent missing-data policy. `usms-edge-deny-spike` uses Sum >20 for two five-minute periods and `notBreaching` gaps. The 20-event exercise threshold should be revisited once genuine denial volume is known. It routes independently because a denial spike can coexist with healthy transcript delivery.

## Cost and sampling budget

For a planning order of magnitude, assume 100,000 application requests daily and 2 KB of logs each. That produces about 6 GB a month before audit and runtime streams. At an illustrative $0.50/GB marginal ingest rate, this stream costs about $3/month before storage and query charges. Broad repeated scans of 6 GB can exceed the ingestion volume many times. A 10% trace sample at that request volume is about 300,000 traces recorded monthly before a reservoir allowance. If the recording rate is on the order of $5 per million, recording would be roughly $1.50 monthly, plus retrieval/scans. The Lab 13 sampling draft uses a baseline reservoir of 2 requests/s and 10% beyond it. At low traffic the reservoir could capture most requests, so measure sampled fraction and exclude or separately sample routine health traffic. These examples use illustrative rates and exclude free tiers, volume discounts and taxes.

For custom metrics, plan a bounded Faculty dimension of four values (science, engineering, arts and other) and bounded Stage of four values (upload, notify, render and delivery), plus viewer-request as a separate edge-specific series. Where both dimensions are combined, cap at 16 application identities per metric. Each separate total adds one. At an illustrative $0.30 per metric-month, 20 identities cost about $6. A student ID introduces up to 30,000 values and potential multiplicative combinations, so keep it in a restricted audit record. First eliminate unbounded dimensions and uncontrolled series. Then reduce log volume at source and constrain queries by time and group. For an organization dominated by trace usage, lower normal sampling after measuring failure coverage. Verify region and tier before budgeting. [CloudWatch pricing](https://aws.amazon.com/cloudwatch/pricing/) · [X-Ray pricing](https://aws.amazon.com/xray/pricing/)

Defer a dedicated real-time anomaly detector. Revisit after several registration cycles if the expected volume and latency profiles vary enough that fixed windows plus synthetic checks miss incidents or regularly page healthy traffic. Before rollout measure baseline traffic by time and faculty, latency by stage, synthetic delivery completion, audit event volume, and how frequently the sampler captures representative failures.
