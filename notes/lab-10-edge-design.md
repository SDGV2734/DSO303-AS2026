# Transcript delivery policy — design proposal

## Authentication before content access

Use Lambda@Edge at **viewer-request** to validate an asymmetric signed session token, its issuer, audience, expiry and permitted transcript subject. Package the required verification keys with a controlled release and plan rotation with an overlap period. The decision must not call the transcript origin. Reject missing, invalid, expired or unauthorized tokens before cache lookup, and ignore caller-supplied identity and faculty headers. Derive faculty only from verified claims; invalid or absent tokens belong in an `unknown` category rather than a fabricated faculty.

This choice permits the needed cryptographic library. A smaller HMAC scheme could instead use a CloudFront Function, but I would first measure verification duration, package size and key-rotation needs. If a simpler scheme meets the same security requirements with substantially lower request cost, that evidence would change the choice. The lab's nonempty `x-usms-student` check is insufficient: a client can invent it and it does not authorize a particular transcript.

Use an **origin-response** function for invariant security headers. The application must not lowercase arbitrary S3 keys unless the uploader enforces the same naming contract, because S3 object keys are case sensitive. Use private origins with CloudFront origin access control and a narrowly scoped bucket policy so clients cannot bypass the session gate by requesting S3 directly. These are production design requirements, not features tested by the local simulation.

## Cache identity and corrections

Use immutable, revision-qualified transcript paths, for example `/transcripts/stu-00417/rev-42.json`. The cache key is that canonical revision path. Do not include the raw token, session cookie, user agent, tracking parameters or unverified faculty header: they would fragment the cache or leak secrets without changing the representation. Every request still passes the subject/revision authorization gate, including cache hits. If different authorized viewers receive different bytes, introduce an explicit representation identifier; do not share that response under the same key.

A **regional function** handles a correction workflow. It writes the new immutable object to two origins and verifies their content before publishing the new revision as current. Sessions carry the authorized revision and a maximum five-minute token lifetime. A refreshed session receives the new revision; tokens issued before the committed correction cannot authorize the old revision beyond their expiry. Set browser caching to require revalidation (or no-store for transcript sensitivity), while a separate CloudFront cache policy permits long caching of immutable authorized representations. Do not use the lab's `public, max-age=300` policy for private browser content. Model clock skew explicitly and choose a token lifetime below five minutes if skew consumes part of the freshness budget.

This trades periodic renewal of lightweight authorization metadata for repeated downloads of large, unchanged transcripts. The five-minute promise concerns new HTTP responses after a committed correction; previously downloaded documents cannot be recalled. Clients must not be allowed to retain a long-lived cached response that bypasses the gate. Versioned filenames are a supported alternative to invalidation; invalidation alone would not clear a browser's cached copy. [AWS cache invalidation and versioning guidance](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/Invalidation.html).

There is an explicit availability trade-off: if the authorization service cannot issue a fresh token after expiry, deny the request rather than serve a potentially superseded version. That is necessary to preserve the stated freshness and authorization guarantees. Measure token-renewal availability and p99 correction-to-publication delay before accepting the five-minute objective.

## Refusal reporting

Log a structured refusal event containing request ID, timestamp, verified faculty if available, and reason code. Never log the raw token or transcript. A **regional aggregation pipeline** collects the logs from every execution region, deduplicates request IDs, and produces faculty/day totals plus a separate unknown category. Reporting is not on the viewer's critical path and should not require an analytics API call from the edge.

Lambda@Edge logs are stored in the region where the execution occurred, so reading only `us-east-1` is insufficient. Regional CloudWatch Logs subscriptions can feed an ingestion pipeline; reconciliation and delivery-delay monitoring are needed if the Dean expects audited totals rather than best-effort operational counts. [AWS edge testing and logging guidance](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/lambda-edge-testing-debugging.html).

## An unavailable origin

Configure a CloudFront **origin group** with primary and secondary private origins and failover conditions for connection failures, timeouts and selected 5xx responses. Serve the same immutable revision from either origin; publishing only after both copies are verified prevents a correction from racing replication. Cache hits can continue without an origin call. On a miss, the secondary supplies the object if the primary is unreachable; if neither can supply the authorized revision, return an error rather than an obsolete transcript.

CloudFront origin failover supports the read methods used here; it is not a general failover mechanism for application writes. [AWS origin failover guidance](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/high_availability_origin_failover.html). Test an isolated primary failure with a cold cache and measure recovery latency before claiming availability. A shared network failure affecting both origins remains outside a single-origin failure guarantee.
