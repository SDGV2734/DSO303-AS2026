# Lab 13 exercises and assessment

## 1. Extract a measurement at ingestion

Run `scripts/utilities/usms-emit-telemetry.sh science 1.23`. The emitter writes a prefixed `USMS_EVENT` record for existing searches and a separate, whole JSON record with `schema=usms.latency` and numeric `seconds`. The filter in `templates/lab-13-metric-filters.json` tests the schema and a nonnegative value and extracts `$.seconds`. A missing schema, boolean latency, or prefixed JSON fails the local contract test. An `ERROR` token can also match a successful message containing the phrase “no ERROR here”. To prevent that false positive in a production migration, use a structured severity field.

`TestMetricFilter` and `PutMetricFilter` returned `UnsupportedOperation`. The emitter publishes separately labelled synthetic metric samples into the same series for the lab graphs and threshold practice. This verifies the data path for direct publication. Native extraction and its value/unit behavior still require AWS verification. The pre-upload fifteen-minute window returned no NotifyCount buckets. The upload/emitter window returned one five-minute bucket with five directly published samples. That comparison cannot verify the filter's default value. See `outputs/lab-13-filter-windows.json`.

## 2. Portable dashboard

`scripts/utilities/usms-generate-dashboard.sh` resolves the account and region from `configs/course.env`. The checked-in dashboard uses placeholders. Widget six displays summed central errors over the last three hours. The verifier checks the six-widget layout, bounds, and overlaps. `PutDashboard` and `GetDashboard` both returned `UnsupportedOperation`, leaving publication and rendering unverified.

## 3. Threshold report

`scripts/utilities/usms-threshold-report.sh` reads every deployed `usms-*` alarm over a 24-hour window. It selects each alarm's exact namespace, dimension set, unit and period. The report calculates the minimum, maximum, and sample-weighted mean and compares the threshold against observed values of the evaluated statistic. A composite has a rule and a metric with no datapoints returns nulls. The older enrolment queue alarm had no recent samples. The 2.43s lag peak exceeded 2s in one bucket, which alone would not satisfy the 2-of-3 policy. Synthetic volume cannot establish the production silence threshold. Compare busy and quiet schedules before enabling paging.

## 4. Observability plan

The incident responses, retention taxonomy, cardinality estimate, and sampling policy are in [the observability plan](../../notes/lab-13-observability-plan.md).

## 5. Readiness for alerting

Run `python3 labs/lab-13-cloudwatch-xray/monitor.py readiness`. The generated draft names the two child alarms and composite, with a page or ticket destination expressed as an account and region placeholder. The successful local readback shows empty action lists on the metric alarms. The composite is a draft because Floci rejects its creation. Five emitter runs across three faculties produced values from 0.34s to 2.43s. The one-hour CloudWatch aggregate includes the seed and Lambda samples. Re-runnable local evidence is in `outputs/lab-13-alerting-readiness.txt`, `outputs/lab-13-alarm-actions-draft.json` and `outputs/lab-13-latency-baseline.json`.

## Assessment

**A. Edge alarm.** `usms-edge-deny-spike` uses `EdgeDenyCount{Stage=viewer-request}`, Sum over 300 seconds, greater than 20 in two of two windows, and `notBreaching` during gaps. The composite draft stays focused on transcript delivery. Denials warrant a separate security response because they can rise while delivery is healthy, including during effective policy enforcement.

**B. Broken alarm.** `Milliseconds` does not select the stored Seconds series, and omitting `Stage=notify` selects a different metric identity. Even after correcting both, a sparse emitter can leave the 60-second evaluation window empty. Average and a 60-second period are valid settings, but Maximum better captures individual delays for this objective. Floci returned three buckets for both unit queries and zero without the dimension. Its statistics endpoint therefore did not enforce the unit on this read. Compare exact-dimension readbacks and timestamps before evaluating the AWS policy. The executed comparison is saved under `outputs/lab-13-assessment-b.json`.

The three inspection commands below check series dimensions, reported units and the presence of points in the evaluation window. Set `START` and `END` to the UTC evaluation boundaries under investigation.

```bash
aws cloudwatch list-metrics --namespace USMS/Application --metric-name TranscriptLagSeconds
aws cloudwatch get-metric-statistics --namespace USMS/Application --metric-name TranscriptLagSeconds --dimensions Name=Stage,Value=notify --start-time "$START" --end-time "$END" --period 60 --statistics Average --query 'Datapoints[].Unit'
aws cloudwatch get-metric-statistics --namespace USMS/Application --metric-name TranscriptLagSeconds --dimensions Name=Stage,Value=notify --unit Seconds --start-time "$START" --end-time "$END" --period 60 --statistics SampleCount --query 'Datapoints[].[Timestamp,SampleCount]'
```

**C. Student identifier.** Dimension cardinality counts distinct values and combinations. At 30,000 students, a student dimension creates up to 30,000 billable metric series per faculty/stage combination and makes aggregate incident detection cumbersome. A student identifier belongs in a restricted structured log when troubleshooting requires it. Retention, access controls and a pseudonymous correlation value keep its handling bounded. Logs cost ingest, retained bytes and query scans. An X-Ray annotation is indexed for filtering sampled traces. A 30,000-value identifier produces sparse search results and may expose sensitive data through trace access. It does not become a custom metric. Tracing cost follows traces recorded and retrieved or scanned. Use faculty and stage for aggregate telemetry, and a restricted correlation lookup for individual cases.

**D. Fault and recovery.** `monitor.py assessment` ran the verifier, replaced the full silence alarm document with one field changed to `missing`, and restored the original document in a finally step. “Silence alarm treats gaps as breaching” was the only failed check. This catches a stopped pipeline that would otherwise settle in `INSUFFICIENT_DATA`. The before, fault and restored output is in `outputs/lab-13-assessment-d.txt`.
