# Lab 10 — Edge Functions with AWS Lambda

## Objective

Build and verify the USMS transcript request flow and upload notifier. Use CloudFront request and response events to exercise the edge handlers, manage published function versions and a regional alias, and prove that the local resources survive a restart.

## Environment

The lab used Docker Desktop, Floci in hybrid storage mode, the AWS CLI v2, Bash and Zsh, Node.js for isolated handler tests, and Python for packaging, verification and the regional handler. The Floci endpoint was `http://localhost:4566` in `us-east-1`, account `000000000000`. All nine preceding environment files loaded successfully. The revised storage check reported `PASS=16 FAIL=0`.

## Implementation

1. I created and tagged the `usms-student-data` origin bucket. Its ARN now identifies an existing resource for the inherited S3 IAM policies. I added `edgelambda.amazonaws.com` alongside `lambda.amazonaws.com` in the original Lambda execution role's trust policy.
2. I packaged the two Node.js handlers with their entry files at the ZIP root, deployed them, and invoked them with CloudFront request and response events. The viewer hook normalized the transcript URI and stamped the student marker. The missing-header case returned an uncached 403 and the simulation stopped there. The origin hook added security and cache headers and appended its marker to the first hook's marker.
3. I published numbered versions, briefly set and cleared user environment variables on the viewer handler, and created the distribution record in Floci. The simulation calls both handlers with a synthetic origin response. The final distribution record `EYS8ZY9C37J2DI` contains all three edge associations after Assessment A.
4. I deployed the Python 3.12 notifier, published versions 1 and 2, and moved `live` to version 2 and back to version 1. I requested an S3 invocation permission with both bucket ARN and account conditions on the alias, then configured `s3:ObjectCreated:*` with prefix `transcripts/` and suffix `.json`.
5. I uploaded the Lab 08 scaling evidence and the Lab 10 allow trace. CloudWatch Logs confirmed the notifier received both matching uploads and could inspect both objects. The negative test wrote a wrong-prefix key and a wrong-suffix key. Both appeared in S3 and neither added a notifier event during the observation window. The synthetic-event test separately exercised the missing-object error path.
6. I published the CSP exercise release, then published updated versions on a dedicated log-only edge role. The assessment deployed and invoked the viewer-response handler. I left the inherited bucket-policy draft unapplied and generated the S3 readiness inventory for the next lab.
7. I recorded function and alias metadata, object keys and ETags, notification settings and CloudFront associations. The inventories matched after stopping and starting Floci. Invoking the chain again produced the expected marker. I saved 25 populated exports to `configs/lab-10.env`. The destructive cleanup script was syntax-checked and left unrun. The named snapshot API returned HTTP 400, so I used the handout’s fallback and verified the contents of `~/floci-data-lab-10.tar.gz` before resuming Floci.

### Reproduce the verification

```bash
source configs/course.env
./scripts/utilities/floci-storage-check.sh
./scripts/utilities/usms-edge-simulate.sh templates/lab-10-viewer-request-denied.json
./scripts/utilities/usms-edge-simulate.sh
./scripts/utilities/usms-edge-report.sh
./scripts/utilities/verify-lab-10.sh
```

The second simulation restores the allow trace used in the S3 handoff. The replayable provisioning and exercise commands are in `lab10.py` and `lab10_checks.py`. Matching source and runtime tests are included. The verifier excludes version-control mutations and prints a reminder for the manual index check.

## Results and evidence

The screenshots were captured directly from macOS Terminal while running the lab commands. The filter exclusions, intentional fault, and restart comparison include evidence saved during the original tests.

![Environment and supported APIs](../../screenshots/lab_10/01_environment.png)

The storage and service checks confirmed persistent local state and support for the lab APIs.

![Viewer-request output](../../screenshots/lab_10/02_viewer_request.png)

The allow result contains the normalized URI and student marker. The deny result contains a 403 and a one-stage trace.

![Edge chain and association readback](../../screenshots/lab_10/03_edge_composition.png)

The two invoked handlers produced a combined marker. The local CloudFront record contains the three numbered associations.

![S3 notifications and filters](../../screenshots/lab_10/04_s3_notification.png)

CloudWatch recorded the uploads that matched the filter. The saved filter test shows that the event count remained unchanged for the two excluded keys.

![Version and role history](../../screenshots/lab_10/05_versions_and_roles.png)

The original and updated code hashes differ. The version-1 record retains its original role. The CSP shown for the qualified version-1 invocation documents the emulator's runtime discrepancy.

![Practical assessment](../../screenshots/lab_10/06_assessment.png)

The viewer-response function produced its required header. The verifier detected the temporary cookie-forwarding fault and passed again after restoration.

![Persistence and readiness handoff](../../screenshots/lab_10/07_persistence.png)

The inventory survived a Floci restart, the edge chain still executed, and the bucket remains ready for the S3 lab.

## Observations and conclusion

- Docker initially failed to start a Lambda runtime because its storage was read-only. Restarting Docker and removing unused older images plus the two approved DSO202 clusters restored enough capacity to run the lab.
- Floci ran Lambda handlers, delivered S3 notifications, and stored CloudFront configuration. The test environment provides no evidence of real CloudFront replication, cache behavior, latency or IAM enforcement.
- The invocation permission retained the specified source bucket ARN. Floci omitted the account condition from its policy readback even though the deployment supplied it. The original exercise's source-ARN verifier passes and reports the omission separately.
- Floci preserved the version-1 role and its original code hash in the version inventory. Its qualified version-1 invocation still returned the newer CSP header. The before-update invocation is the evidence for the original four headers.
- The lab's viewer hook checks header presence. Deploying transcript access in production would require validating the session token and authorizing the requested subject before cache lookup. The design exercise also explains why the lab's example cache TTL cannot guarantee a five-minute correction window.

See the [exercises and assessment](exercises.md), [review answers](../../notes/lab-10-notes.md) and [edge delivery design](../../notes/lab-10-edge-design.md).
