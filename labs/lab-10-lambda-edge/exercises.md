# Lab 10 independent exercises and assessment

All CLI examples assume `source configs/course.env` has selected the local Floci endpoint.

## Exercise 1 — Add Content-Security-Policy

I added `Content-Security-Policy: default-src 'self'` in the origin-response handler's `SECURITY_HEADERS` map, rebuilt its ZIP, ran `aws lambda update-function-code`, and published version 2. The distribution temporarily referenced origin-response version 2 before Exercise 2 advanced it to version 3.

The baseline invocation returned HSTS, X-Content-Type-Options, X-Frame-Options and Referrer-Policy. The updated invocation also returned CSP. The version list shows different code hashes for versions 1 and 2. However, the version-1 invocation returned CSP even when I passed the full version-1 ARN and Floci reported `ExecutedVersion: 1`. The baseline and metadata establish the change and retained version record. This build did not provide a successful runtime demonstration of the old version's original behavior.

Evidence: `outputs/lab-10-origin-response.json`, `lab-10-ex1-origin-v2.json`, `lab-10-ex1-origin-qualified-arn.json`, `lab-10-origin-version-metadata.json` and `lab-10-ex1-distribution-config.json`.

## Exercise 2 — Isolate edge permissions

I created `usms-edge-exec-role` with the two-principal trust policy and attached `USMSEdgeBasic`, which permits log creation and writes under the edge functions' log group names. It grants no S3 actions. I changed the edge functions' role with `update-function-configuration` and published viewer-request version 2 and origin-response version 3. The notifier stayed on `usms-lambda-exec-role`.

`aws lambda list-versions-by-function` shows the original role on both version-1 records and the dedicated role on the new records. The published version contains the role ARN that was set at publication. Selecting the old version would select its old role ARN on AWS. IAM permissions attached to that role can still change independently.

## Exercise 3 — Edge readiness report

```bash
./scripts/utilities/usms-edge-report.sh
```

The JSON report discovers course functions dynamically. It lists runtimes, memory, timeout, numbered versions, aliases, environment and VPC settings, and checks the caps specified by the handout. The base exercise reports three functions. Assessment A adds a fourth, viewer-response, which is also eligible. The regional notifier fails the lab criteria because it has user environment variables and its `live` alias is not an eligible association target. A numbered notifier version would remove the alias objection but would still contain the environment variables. Under the explicit numeric predicates in Exercise 3, its 256 MB and 30-second configuration fits the non-viewer bounds, and the environment variables are the concrete failing predicate.

## Exercise 4 — Transcript delivery design

The design covers session validation before cache lookup, revision-qualified cache keys, logging and refusal aggregation, and origin failover. [Transcript delivery design](../../notes/lab-10-edge-design.md)

## Exercise 5 — Prepare the S3 lab

`./scripts/utilities/lab-10-s3-readiness.sh` resolved all seven role grants against IAM and validated that the resource ARNs name `usms-student-data`. The wildcard principal appears in a TLS enforcement deny statement. It is not a role grant. The existing draft stayed unchanged and S3 returned `NoSuchBucketPolicy`.

I uploaded `transcripts/evidence/lab-10-edge-trace.json`. The notifier's CloudWatch log named the object and recorded `readable: true`. The readiness output records the bucket, three keys under the transcripts prefix, notification destination and filter, published versions, and CloudFront support.

## Assessment A — Viewer response

I deployed `usms-edge-viewer-response` with Node.js, 128 MB and five seconds, invoked it with the hand-built viewer-response event, and confirmed `x-usms-served-by: usms-edge`. I published version 1 and added its numeric ARN as the third association. The local CloudFront configuration readback contains `viewer-request:2`, `origin-response:3` and `viewer-response:1`, where the numbers are the Lambda versions.

## Assessment B — Diagnose association failure

The proposed function exceeds the viewer memory cap of 128 MB, sets a user environment variable, and references an alias rather than a numbered version. Invocation tests do not validate CloudFront association constraints.

```bash
aws lambda get-function-configuration --function-name their-fn --query MemorySize --output text
aws lambda get-function-configuration --function-name their-fn --query Environment.Variables --output json
aws cloudfront get-distribution-config --id "$DIST_ID" \
  --query 'DistributionConfig.DefaultCacheBehavior.LambdaFunctionAssociations.Items[?EventType==`viewer-request`].LambdaFunctionARN' --output text
```

The first output is 256, the second is a populated mapping, and the third ends in `:prod` if the examined configuration contains the proposed ARN. If CloudFront already rejected the update, inspect the submitted JSON instead of expecting it to appear in the deployed record.

## Assessments C and D — Replication and verification

The replication explanation is in `outputs/lab-10-assessment-c.md`. The fault injection and recovery log is in `outputs/lab-10-assessment-d.txt`. Changing only cookie forwarding from `none` to `all` caused the cache cookie-forwarding check to fail. An existence-only check would have passed because the configuration file still existed.
