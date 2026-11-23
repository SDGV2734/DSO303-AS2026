# Lab 12 review notes

**Support path A for Docker, ECR and ECS.** The CodeDeploy list API answered. A blue/green rollout remained a design exercise. The native CodePipeline ECS provider rejected the deployment action on this Floci build.

## 1. What an image-only deploy cannot change

An image-only action will not change container memory, injected environment variables, or the CloudWatch log driver. I would make each of these changes in a reviewed task definition, register a new revision, and update the ECS service to use that revision. For shared configuration I would also consider an external configuration store with a defined reload policy. A migration to a different deployment controller needs a separate implementation plan because traffic routing and autoscaling are involved.

## 2. The two wildcard permissions

ECR's GetAuthorizationToken authenticates a principal to the registry and has no repository resource to scope in that statement. Repository permissions still constrain what that principal can do with the token. Task registration creates a new object, so a wildcard is convenient for arbitrary revisions, but current ECS authorization documentation lists task-definition resources, compute mode and privileged status for RegisterTaskDefinition. Those documented fields can narrow the operation. They cannot express an approved image digest or an approved task-definition body. I would treat the token wildcard as an API limitation and the task-registration wildcard as a scope choice to revisit. [ECS service authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html)

## 3. Tags and digests

A digest refers to one manifest and makes a release reproducible even if somebody retags the image. A tag is a readable pointer. Pinning digests requires explicit changes when a new approved patch is available, which can slow security updates if the organization has poor release automation. A sound compromise is to retain readable release tags for humans and use approval automation to resolve and record the digest at deployment.

## 4. What a circuit breaker misses

A service can start, pass a shallow health endpoint, and still return incorrect enrolment data. A deployment circuit breaker cannot infer this from task startup. End-to-end synthetic transactions and alarms on errors or business-level outcomes can detect it. In the local drill Floci called revision 5 completed while the old tasks still ran, so the emulator's deployment status was not evidence that the r8 image existed or worked.

## 5. Replace-only configuration

These APIs accept a complete desired document with ordered sections, nested objects and sometimes duplicate or renamed identifiers. A merge API would need rules for retaining omitted fields, deleting a member, matching objects with the same name and ordering independently modified stages. Reading the existing document and replacing it explicitly makes those choices reviewable. I preserved the existing pipeline stages and artifact names when adding Deploy.

## 6. Why policy version creation is separate from activation

A new version can be prepared, reviewed and reserved for a later promotion. A separate default selection makes that change explicit and permits rollback to the previous version without editing any role attachments. In this lab I retained v1 for both policies and set the new v2 as default after checking the changes.

## 7. Proving reviewed code ran

Execution history identifies the S3 revision and CodeBuild job. The deployment transcript links that job to an image reference and service revision. The digest ledger records which manifest the tag resolved to at specific times. None of those records ties a manual source ZIP to reviewed repository bytes. A signed build attestation containing the reviewed commit ID, source archive hash, build ID and image digest would link the two. The local r7 image was pushed from the host, so the running container itself reports build ID `local`.

## Step observations

- The ECR sidecar already publishes port 5100. Publishing the whole range on the main Floci container caused a Docker bind conflict, so I removed the redundant mapping. The repository API returned an unprefixed image URI while image indexing looked in an account-and-region path. I pushed identical manifests to both paths and compared the API digest with the client push and pull.
- The inherited revision-2 response omitted container healthCheck and logConfiguration. The new task definition preserved the fields the API returned, and the live workload was checked separately with the existing ALB health check and inside both containers.
- Privileged mode permits elevated build-container operations where the runtime supports them. It does not guarantee that the local runner has a Docker CLI or daemon. The Floci project used explicit pre-pushed-image mode and ran the buildspec with a host-built r7 image.
- If Deploy consumes SourceOutput, the action searches the source ZIP for `imagedefinitions.json`. The output file is produced during Build and is missing from the source ZIP, so Deploy is the stage that reports the failure.
- I deregistered revision 5 after restoring revision 4. The audit evidence retains the bad ARN and its missing r8 image. A later task-definition lookup marks the bad revision `INACTIVE`.
- Both policies retain v1 and use v2 by default. The draft pipeline policy in this directory used a broad ECS statement. The final v2 separated the service update statement, scoped it to the enrolment service ARN, and kept task registration separate from the two conditioned PassRole grants.
