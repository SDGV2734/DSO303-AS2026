# Lab 10 — Review questions and implementation notes

## 1. Moving the enrolment API to the edge

The two strongest objections are data locality and execution constraints. A request served near the viewer still crosses back to the application's regional database; moving the application can add that round trip to every database operation. Lambda@Edge also cannot use the normal VPC attachment, user environment variables or layers that a regional application may require. An enrolment transaction needs authorization, concurrency control and durable writes, not merely a fast response header.

The proposal makes sense for a small, stateless front-door decision whose inputs already accompany the request: for example, verifying an appropriate signed token or redirecting a visitor before requesting regional content. That moves only the necessary request-path logic, while the transactional API remains near its data.

## 2. CloudFront Functions and Lambda@Edge

CloudFront Functions uses a restricted JavaScript runtime and viewer-request/viewer-response events. Lambda@Edge uses Node.js or Python and additionally supports origin-request/origin-response events, libraries and broader network access. CloudFront Functions is generally the lower-cost choice for small per-request transformations; exact prices and runtime capabilities must be checked before a production estimate.

I would append `/index.html` in a CloudFront Function at viewer-request. For JWT verification, the signing algorithm matters: a compact HMAC validation can fit CloudFront Functions, whereas an RSA/JWKS workflow is better suited to Lambda@Edge with the required cryptographic library and a deliberate key-refresh strategy. I would use Lambda@Edge for a direct DynamoDB lookup for a per-user redirect, with a short timeout and a failure policy. If the redirects can be precomputed, CloudFront KeyValueStore could remove the regional lookup.

The current [AWS comparison](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/edge-functions-choosing.html) now describes limited origin network access for CloudFront Functions. Therefore the older blanket statement that it has no network access is not used here.

## 3. Security headers and the cache

Origin-response runs after an origin fetch, before CloudFront stores the response. Its security headers can therefore be reused on cache hits. Viewer-response runs on the supported viewer-response path, including cache hits, so adding the same constant header there normally repeats work.

A header that must be computed independently for each request would justify viewer-response. It must not be baked into a shared cached response. The assessment's `x-usms-served-by` header demonstrates the trigger contract, although a constant header does not itself require that trigger.

The supplied `max-age=300, s-maxage=3600` policy does **not** guarantee that corrected origin content reaches every viewer within five minutes: the edge may serve its old object for an hour, and a later browser fetch may cache it again. Exercise 4 supplies a separate design. Similarly, the lab's public caching directive and header-presence gate are teaching fixtures, not a production privacy or authentication design.

## 4. The two permissions

S3 is the caller of `lambda:InvokeFunction` on `usms-transcript-notifier:live`. The function's resource policy authorizes that service-to-function call. Once the handler runs, it uses its execution-role credentials to call S3 `HeadObject`, which requires the relevant object-read permission, and to write logs.

Removing the resource-policy grant prevents the authorized S3 trigger path on real AWS. S3 may also reject a new notification configuration during destination validation. Removing object-read permission from the execution role leaves invocation possible but makes the object check fail. This handler catches that exception, logs `readable: false`, and returns a processed-key summary; it does not prove that the object was read. Removing logging permissions separately damages the durable evidence. Floci's stored policies must be inspected because a successful local invocation is not proof of IAM enforcement.

## 5. Source conditions and the confused deputy

An unscoped S3 service-principal grant does not identify which customer's bucket is allowed to invoke the function. An attacker controlling a different bucket could attempt to configure a notification aimed at that function and induce unwanted processing or cost. The source ARN restricts the calling resource to `usms-student-data`; the source account binds the permission to its owner. The account condition also matters if a bucket name is ever deleted and recreated by another account.

Lab 09 used source-account and source-ARN conditions in service trust policies. Both mechanisms constrain a trusted service acting on behalf of a specific customer resource. They authorize different calls—role assumption versus function invocation—but address the same cross-service ambiguity.

## 6. Why a successful update can still be invalid for the edge

Environment variables are legal on an ordinary regional Lambda function. Updating `$LATEST` therefore need not fail. When a published version is associated with CloudFront, CloudFront applies Lambda@Edge restrictions to that referenced version. A regional API success does not establish eligibility for a different service's use of the resource.

The workflow removes the demonstration variables and statically checks the function configurations and numbered association ARNs. Published versions retain the configuration they captured, so checking only `$LATEST` would be insufficient for a production association. The restrictions also require creation in `us-east-1` and both Lambda service principals in the execution-role trust. See [AWS restrictions](https://docs.aws.amazon.com/AmazonCloudFront/latest/DeveloperGuide/lambda-at-edge-function-restrictions.html).

## Handout corrections applied

- Paths resolve the real checkout instead of the nonexistent `~/aws-floci-course` directory. The shell setup script saves a private backup before adding a startup hook.
- The existing Lab 01 value `USMS_ROLE_LAMBDA` is an ARN, although several PDF commands treat it as a role name. Operations use the actual name `usms-lambda-exec-role`.
- New resource tags and event request IDs use Lab 10 rather than copied Lab 06 values.
- The origin header comment is corrected: a one-hour shared-cache TTL is not a five-minute freshness guarantee.
- Invocation metadata is checked for `FunctionError`; an HTTP 200 alone does not indicate handler success.
- The notifier receives an explicit local S3 endpoint. Its connection/read timeout is bounded, and a failed read remains visible in the log.
- The readiness inventory is valid JSON rather than human-readable text saved with a `.json` extension.
- The verification script checks a positive object count, both notification filters, and the stored source ARN. It reports a separate limitation when the requested source-account condition is absent from the readback.
- Assessment A adds a third association. Verification expects three after its evidence file exists, rather than permanently asserting two.
- Version-control checks are reserved for manual execution. Automated ignore-rule checks do not claim to inspect the index or history.
- The PDF uses a five-second viewer timeout in its rubric. The implementation retains five seconds; the current AWS comparison reports a different maximum. A production deployment must recheck current quotas and runtime support, including the handout's `nodejs20.x` choice.

## Recorded environment incident

The first Lambda invocation failed before executing the handler: Docker's runtime metadata filesystem was read-only. The host initially had approximately 490 MB free. Docker Desktop was restarted; 21 unused older socat image tags were removed. Both stopped DSO202 clusters were removed after explicit selection. Their volumes and all Floci/USMS containers were retained. An old node image was retained because Docker Desktop's own Kubernetes cluster still referenced it.
