# Lab 12 independent exercises

## 1. Alternate base image

I kept `VERSION` at r7 and built `r7-alt` from the inherited public ECR stable Alpine nginx image. The ECR API reported 22,105,296 bytes for r7 and 26,325,119 bytes for r7-alt. Docker history listed 21 and 22 entries respectively. Some history entries record metadata instructions rather than filesystem layers, and the base images include different nginx and operating-system content. ECR reports registry image size, while Docker's local figures reflect different storage and compression accounting. The alternate image was never deployed.

## 2. Tag immutability

I set `usms-enrolment` to `IMMUTABLE` and attempted to reuse r7 with the alternate manifest. The ECR API reported that PutImage was unsupported, and the underlying Docker registry accepted the replacement push. This installation stores the mutability flag without enforcing it on that data path. I returned the repository to `MUTABLE` and restored the original digest. The buildspec uses a release number plus a unique suffix for new Docker-capable builds. Floci's explicit pre-pushed mode references the already verified release tag and does not republish it.

Immutable tags make planned release identifiers stable and simplify tracing, at the cost of using a fresh tag for every rebuilt artifact. Pinning the manifest digest still matters when deploying across registries or when enforcing the approval decision.

## 3. Blue/green scaffold

I created `usms-enrolment-tg-green` with the production group's IP target type, HTTP port 80, path `/`, and HTTP 200 matcher. The port-8080 test listener forwards to the green group. I inserted both listener ARNs in the deployment-group document and parsed it with the AppSpec. The ECS service stayed on its existing rolling controller. No traffic shift or CodeDeploy lifecycle hook ran.

## 4. Pipeline permissions

The v2 policy could let a compromised pipeline cause the approved enrolment service to run an unreviewed image under the existing task role. The resulting workload would receive the data permissions already granted to that role. PassRole limits the choice of role but does not authenticate the image.

I kept v2 active for the lab rather than claiming that an IAM-only v3 can enforce reviewed image content. Current ECS IAM authorization supports narrowing task-definition resources and some registration attributes, but the listed conditions have no image-digest predicate. I would put registration behind a dedicated deployment broker that verifies approved signed digests, restrict the pipeline to invoking that broker, and reduce the runtime role's data permissions. [ECS authorization reference](https://docs.aws.amazon.com/service-authorization/latest/reference/list_ecs.html)

## 5. Release audit and mutable tag trial

The command-backed audit in `outputs/lab-12-release-evidence.md` follows the r7 S3 version, pipeline execution, CodeBuild ID, ECR digest, registered revision and two running tasks. The deployment action failed, so the fallback used the build's image-definition file to register the revision.

I retagged r7 to the alternate manifest and observed a different ECR digest while the service still pointed to revision 4. I did not deploy the changed tag. I logged the changed digest and then restored the original r7 digest. The ledger retains the original, changed and restored mappings.

The Practical 7 submission is `outputs/lab-12-assessment.md`. It includes the immutable results repository and r1 digest, the results task family with the two inherited roles, the release evidence and its limits, the manual approval design, and the verifier result. The Git index check is reserved for manual execution.
