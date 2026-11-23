# USMS Project Checkpoint 01

## Scope and dependencies

The University Student Management System practicals share a Floci runtime and a durable local data directory. The original IAM exercise established the application, build, and runtime identities. The networking practicals then defined the USMS VPC, subnets and security boundaries. These are prerequisites for EC2, ECS and the local Kubernetes control-plane exercises. Their declared IDs and names live in the earlier `configs/lab-*.env` files. The [generated inventory](inventory.txt) captures the current resource view. On this workstation the endpoint is `http://localhost:4566` in `us-east-1`.

The enrolment application uses a separately packaged container. The Lab 12 ECR repository holds the release image, ECS references it in a task definition, and the service points at its deployed revision. The ECS load balancer resource and target group describe the intended entry point. Generated ECS containers use the local Docker network and emulator registry. The local Kubernetes work is a parallel platform exercise. This checkpoint's transcript upload goes through S3 and a regional Lambda and has no dependency on the Kubernetes control plane or ECS.

## CI/CD and the release boundary

CodePipeline stores source, build and deploy action definitions. Its build artifact is a zip containing `imagedefinitions.json`, which maps the ECS container name to an ECR image URI. Lab 12 preserved the failure result from Floci's native execution and exercised a direct S3 artifact path plus a verified ECS service transition. The r7 desktop deployment is a separate verified outcome from the native pipeline attempt. The stages provide a place to connect build, scanning, approvals and deploy on AWS. A missing-image deploy exercise saved its failed state and restored the previously healthy revision. Lab 12 also produced a separate results-service scaffold.

IAM separates the CodeBuild build role and the pipeline role. The service task execution role can retrieve the image and send logs, while the task role is for application access. The local policy simulator and service APIs cannot establish which calls real AWS IAM would authorize with these conditions. Validate that when moving the deployment to a staging account.

## Transcript slice demonstrated here

```text
Synthetic transcript object
          |
          v
usms-student-data / transcripts/science/
          |
          | S3 ObjectCreated:Put notification
          v
usms-transcript-notifier : live -> published version 4
          |                                  |
          | HeadObject in S3                  | PutMetricData
          v                                  v
USMS_NOTIFY + USMS_SUMMARY             USMS/Application
Lambda log group                       processed total / faculty / lag
```

The S3 notification uses a prefix filter and a qualified function ARN. Lambda's resource policy scopes the source bucket. The function keeps the Lab 10 output contract and checks S3 metadata using the regional endpoint. Lab 13 added a least-privilege telemetry policy to the Lambda and EC2 roles. The synthetic fixture contains no student information. Uploading a distinct key through S3 resulted in two correlated log records containing the same key and request ID, and the undimensioned processed total increased by one. The traced alias was deliberately rolled back for one direct fixture invocation and restored. [End-to-end evidence](evidence/end-to-end.txt) · [Lab 10 verifier](evidence/verify-lab-10.txt)

## Observability and persistence

Application logs use 30-day retention and USMS Lambda logs 14 days. `USMS/Application` has a total processed series, bounded dimension sets and lag in seconds. The lab emitter produces a labelled five-run baseline and synthetic notification/error and JSON extraction samples in the local emulator. Live workload evidence comes only from the S3 upload and Lambda-initiated metrics. The lag and silence alarms ask different questions: whether a measured delay is excessive and whether the delivery path has emitted any volume. The edge alarm is independently configured for security denials. The plan records policies about incident severity, audit access and cost.

The local emulator accepts the alarm threshold and missing-data configuration, manual state changes, and metric reads. Floci rejected metric filters, Logs Insights, dashboards, composite alarms, alarm history and X-Ray calls. Their definitions and recorded API responses are in the lab. The faculty query was answered using stored events and JSON parsing. The published Lambda configuration shows Active tracing but the runtime produced no trace ID. Real delivery of events to SNS and automatic alarm evaluation are future verification steps. [Telemetry evidence](evidence/telemetry-inventory.txt) · [Lab 13 verifier](evidence/verify-lab-13.txt)

An ordinary stop/start preserved the Lab 13 alarm configuration, names and retention settings, Lambda live alias and both policy attachments. The same three minute buckets of lag data were returned before and after. The snapshot API returned HTTP 400. A checked tar archive of the stopped runtime was saved outside the workspace. [Persistence capture](../../screenshots/lab_13/07_persistence_snapshot_and_verification.png)
