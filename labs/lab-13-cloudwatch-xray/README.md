# Lab 13 — Monitoring with CloudWatch and X-Ray

## Objective

Add centralized logs, bounded application metrics, notification-lag and silence alarms, and trace correlation to USMS. Verify the existing S3 transcript notification end to end, document what the local emulator supports, and preserve the project checkpoint.

## Environment and tools

The lab ran on macOS using Docker Desktop, Floci Community 1.7.0 in hybrid persistence mode, AWS CLI v2, Python 3, Lambda Python 3.12 with boto3, Bash, and jq. The emulator used region `us-east-1` and endpoint `http://localhost:4566`. Evidence images are direct macOS Terminal captures. The lab configuration contains 28 populated exports and declares whether the X-Ray and Insights calls are available.

## Implementation

1. **Central logs and IAM.** Created `/usms/central/application`, assigned 30-day retention to the `/usms/` groups and 14-day retention to USMS Lambda groups, then wrote structured seed events in timestamp order. Tested a notifier marker, a central error marker and a whole-JSON latency extraction pattern. The observability policy grants logging at the USMS stream scope, constrains CloudWatch writes to `USMS/Application`, and permits the X-Ray telemetry and sampling calls. It is attached to the Lambda execution and EC2 application roles.
2. **Metrics and the notifier.** Seeded `TranscriptsProcessed`, `TranscriptLagSeconds` and `EdgeDenyCount`. The handler publishes an undimensioned processed total and a faculty series, then records elapsed notification time in Seconds with `Stage=notify`. It keeps the original response and `USMS_NOTIFY` marker and adds `USMS_SUMMARY`, request ID and trace ID when available. Published the instrumented version 3 and the Active tracing configuration as version 4. Switched the existing `live` alias, directly invoked version 4 through it, rolled back and invoked version 1, then restored version 4. The S3 notification configuration compared equal before and after.
3. **End-to-end S3 delivery.** Uploaded a distinct synthetic object to the existing transcript prefix. The returned ETag, exact key, readable object metadata and two correlated Lambda log records were captured. The undimensioned CloudWatch processed sum rose from 2 to 3. The runtime trace ID was null and the log still provided a request ID.
4. **Logs, trace and aggregation exercises.** Sent matched and unmatched filter test cases and attempted registration. The emitter generated five synthetic events across science, arts and engineering, including whole-JSON records for the extraction exercise. Because Floci rejected filter operations, the emitter directly publishes synthetic `NotifyCount`, `CentralErrorCount`, and `TranscriptSecondsFromLogs` inputs for statistics practice. It does not establish that native filters produced points. The session lag samples ranged from 0.34s to 2.43s. The native Insights call was rejected. The `FilterLogEvents` fallback recovered the faculty counts science 5, engineering 3, and arts 2. Prepared consistent X-Ray segment, subsegment and downstream documents and a 10%/2-per-second sampling rule. Floci rejected trace ingestion, trace retrieval, service graph and sampling APIs. The accepted-trace ledger is empty.
5. **Alarms and dashboard.** Applied lag Maximum >2 Seconds for 2 of 3 one-minute periods, silence Sum <1 for 3 of 3 five-minute periods, and the edge denial alarm. Forced the lag alarm to `ALARM`, verified it there, and restored `OK`. Floci rejected retrieval of alarm history. Its CloudWatch Query response exposed fields its JSON response omits, so the verifier uses the Query readback for missing-data policy, unit, and required breach count. Prepared the composite OR rule, a six-widget portable dashboard and a three-alarm SNS action draft. The composite and dashboard write APIs rejected those documents. The SNS draft uses valid placeholder ARNs and remains unapplied. Its validation reports the composite as absent. The two core metric alarms have empty action lists.
6. **Persistence and regression.** Injected `missing` on the silence alarm using its full configuration and observed exactly one failed verifier check. Restored `breaching` and verified again. The stop/start comparison found the same configuration and three lag datapoint buckets. The snapshot API responded HTTP 400, so a tar archive was created while Floci was stopped and checked with `tar -tzf`. It is stored outside the repository at `~/floci-data-lab-13.tar.gz`. The end-of-course cleanup passed Bash syntax validation and was left unrun.

From the workspace root, the principal verification commands are

```bash
source configs/course.env
source configs/lab-13.env
./scripts/utilities/verify-lab-10.sh
./scripts/utilities/verify-lab-13.sh
./scripts/utilities/usms-threshold-report.sh
./scripts/utilities/usms-generate-dashboard.sh
```

The [exercises and assessment](exercises.md), [review questions](../../notes/lab-13-notes.md), [observability plan](../../notes/lab-13-observability-plan.md), and [checkpoint](../../project/checkpoint-01/architecture.md) provide the design and repeatable experiments. Raw local readbacks remain under `outputs/`. The project checkpoint includes a small submission copy of the relevant evidence.

## Results and screenshots

### Supported APIs and retention

The support probe and live log group readback show the capability flags and configured retention windows.

![Support and log retention](../../screenshots/lab_13/01_support_and_retention.png)

### IAM policy and metric identities

The two role attachments and the registered metric names include both the total and dimensioned series.

![IAM and metric series](../../screenshots/lab_13/02_policy_and_series.png)

### Alias rollback and S3 delivery

The good and rollback invocation versions, restored alias, two correlated log lines and total metric delta cover the end-to-end path.

![Alias rollback and S3 upload evidence](../../screenshots/lab_13/03_alias_rollback_and_s3_delivery.png)

### Baseline and faculty query

The terminal shows the actual CloudWatch buckets, faculty aggregation and threshold report.

![Latency baseline and log query](../../screenshots/lab_13/04_latency_and_log_query.png)

### Alarm transition and missing-data regression

The lag alarm reached the forced state and was restored. The silence regression triggered one isolated check and the rerun passed.

![Alarm states and fault recovery](../../screenshots/lab_13/05_alarms_and_fault_recovery.png)

### Dashboard, filter and tracing API responses

The six dashboard widget names and live error responses show which definitions still need native AWS verification.

![Dashboard definition and provider responses](../../screenshots/lab_13/06_dashboard_filters_and_trace.png)

### Restart, snapshot and final verification

Both metric data and configuration survived the restart. Lab 10 returned `PASS=51 FAIL=0`. Lab 13 returned `PASS=50 FAIL=0 SKIP=6` with explicitly unsupported APIs recorded, and the archive listing verified 623 entries.

![Restart and verifier evidence](../../screenshots/lab_13/07_persistence_snapshot_and_verification.png)

## Observations and conclusion

A live upload proved that S3 routing, alias resolution, object access, structured logs and direct metric writes worked in this environment. The silence alarm's missing-data setting determines whether a stalled notifier is visible when it records no latency at all. The forced-state drill checked configuration and operator readback. AWS evaluation, action delivery, native dashboard/filter behavior and trace propagation remain necessary staging checks. [CloudWatch missing-data semantics](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/alarms-and-missing-data.html) · [Lambda active tracing](https://docs.aws.amazon.com/xray/latest/devguide/xray-services-lambda.html)
