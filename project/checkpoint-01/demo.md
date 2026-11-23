# Eight-minute checkpoint demo

| Time | Show | Evidence |
| --- | --- | --- |
| 0:00–1:00 | Resource inventory and the two release paths. Explain where ECS, S3 and the regional function fit. | [Inventory](inventory.txt) |
| 1:00–2:00 | Show log retention, low-cardinality series and the telemetry policy on both roles. | [Retention capture](../../screenshots/lab_13/01_support_and_retention.png) · [IAM and metrics capture](../../screenshots/lab_13/02_policy_and_series.png) |
| 2:00–4:00 | Run the synthetic upload demo. Find its exact key in the log records, and compare the processed count before and after. Show version 1 rollback and restored live version 4. | [Delivery evidence](evidence/end-to-end.txt) · [Terminal capture](../../screenshots/lab_13/03_alias_rollback_and_s3_delivery.png) |
| 4:00–5:30 | Read the lag baseline, show the faculty query fallback and explain which missing-data policy catches stalled delivery. | [Latency capture](../../screenshots/lab_13/04_latency_and_log_query.png) |
| 5:30–6:30 | Demonstrate what the fault injection isolated. Inspect stored alarm state before explaining the composite draft. | [Alarm capture](../../screenshots/lab_13/05_alarms_and_fault_recovery.png) |
| 6:30–8:00 | Show the recorded provider limits, restart equivalence and next integration steps. | [Provider response capture](../../screenshots/lab_13/06_dashboard_filters_and_trace.png) · [Persistence capture](../../screenshots/lab_13/07_persistence_snapshot_and_verification.png) · [Gaps](gaps.md) |

From the workspace root, rerun the upload with `python3 labs/lab-13-cloudwatch-xray/monitor.py demo`. The demo creates a new synthetic object key and prints the Lambda match count. `outputs/lab-13-demo.json` contains the corresponding API response and metric readbacks. The checkpoint text preserves the original demonstration.
