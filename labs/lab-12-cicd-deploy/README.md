# Lab 12 — Deploying to Amazon ECS from the Pipeline

## Objective

Extend the Lab 11 pipeline with an ECS Deploy stage, publish release images to private ECR, and trace an image definition to the running enrolment service. Verify recovery from a missing image and prepare the blue/green design and Practical 7 assessment.

## Environment and inherited state

The lab used Docker Desktop, Floci in hybrid mode, AWS CLI v2, Bash, Python, jq and Ruby's YAML parser. Requests targeted the local account `000000000000` in `us-east-1`. The Lab 11 verifier passed 48 checks. Docker, ECR and ECS support selected Path A. The CodeDeploy list API responded, but the blue/green implementation was limited to the design and load-balancer scaffold.

## Implementation and results

1. **Registry.** I first published the handout's ECR range and confirmed the service survived the Compose recreate. The main container's 5100 binding prevented Floci's ECR sidecar from starting, so I let the sidecar publish port 5100. I created the scan-on-push, AES256 repository and derived the login host from its URI. Token login used standard input and a temporary Docker credential directory. Floci indexed manifests under an account-and-region path, so I published identical manifests to the advertised URI and indexed path. The r6 digest matched the registry API and the pull by digest after removing the local tags.
2. **Image and manual deployment.** The Dockerfile copies only the built `dist/` tree. I extended the existing buildspec to publish unique image tags when Docker is available and accept an explicit pre-pushed tag for the local runner. All eight smoke tests passed. I used describe → strip → register to create revision 3 and preserved the inherited CPU, memory and roles. The baseline readback contained no container-level health check or log configuration to copy. The production target group's HTTP health check remained unchanged.
3. **Pipeline configuration.** I promoted both managed policies to v2, set the CodeBuild privileged flag and repository variable, and updated the existing pipeline with Source → Build → Deploy. The native run recorded the source revision but failed at the Build artifact handoff. I retried with direct S3 input and artifact output. CodeBuild succeeded and its ZIP contained `imagedefinitions.json` at the root. Floci then failed Deploy with `Provider ECS is not available in Floci CodePipeline`. I restored the project to its canonical CODEPIPELINE modes after collecting the artifact.
4. **r7 rollout.** The artifact-driven fallback registered revision 4 and pointed the service at it. Floci changed the service record while the old tasks kept running. I temporarily scaled from two to three and verified a new r7 task started before replacing the two old tasks one at a time. I restored the desired count to two and checked both running containers' release metadata and `/healthz.html`; both served r7 and returned `ok`. The host prepared the ECR image. The CodeBuild job prepared its deployment artifact.
5. **Rollback and tag drill.** I registered revision 5 with an absent r8 tag and observed that Floci marked the deployment completed while retaining the working tasks. I restored revision 4 and deregistered revision 5. I tested a second nginx base, attempted to overwrite an immutable tag, and demonstrated how a mutable tag can change without changing the task definition. I restored the original r7 digest and left the enrolment repository mutable.
6. **Scaffold and assessment.** The live green target group and port-8080 test listener supply the ARNs in the validated CodeDeploy document. The existing service controller and production listener were preserved. For the assessment, I pushed `usms-results:r1` to a separate immutable repository and registered the `usms-results:1` task definition.
7. **Handoff.** The verifier finished at **46 passed, 0 failed** and the environment file contains 26 exports. The named snapshot endpoint returned HTTP 400, so I verified the filesystem archive at `~/floci-data-lab-12.tar.gz` and resumed Floci. After Docker Desktop also recovered from a macOS memory interruption, the watcher again found two r7 tasks and verification again passed 46 checks. The archive covers the persistent Floci directory. The ECR sidecar retains its separate Docker volume. The destructive course cleanup script passed syntax validation and was left unrun.

## Terminal evidence

The images below are direct macOS Terminal screenshots. Some commands display preserved records from earlier runs where reproducing the same state would affect the service.

![Deployment support and sidecar port](../../screenshots/lab_12/01_support_and_registry_ports.png)

The probe results, sidecar port, repository settings and ECS service survival across the Compose recreate.

![r6 image and digest pull](../../screenshots/lab_12/02_r6_push_and_digest_pull.png)

Token login, Docker push, registry digest and successful digest pull.

![Revision 3 and policy defaults](../../screenshots/lab_12/03_r6_revision_and_policy_versions.png)

The revised image, inherited task resources and the two v2 policy defaults.

![Pipeline actions and deploy artifact](../../screenshots/lab_12/04_pipeline_and_artifact.png)

The pipeline's three stages, both native execution failures, and the actual image definition read from the successful build ZIP.

![Live r7 tasks](../../screenshots/lab_12/05_r7_live_tasks.png)

The two live task revisions and the checked r7 release and health responses.

![Rollback drill](../../screenshots/lab_12/06_missing_image_rollback.png)

The emulator's misleading state for the missing image, the inactive bad revision and the restored service.

![Alternate base and tag behavior](../../screenshots/lab_12/07_tag_mutability_and_base_sizes.png)

Compressed registry sizes and the original, changed and restored r7 digests.

![Blue/green scaffold and results assessment](../../screenshots/lab_12/08_blue_green_and_results.png)

The existing production and new test listeners, immutable results repo and registered results task.

![Verification and snapshot](../../screenshots/lab_12/09_final_verification.png)

The final verifier count, 26 handoff values and snapshot archive.

## Conclusion

The lab verified registry push and pull, actual r7 containers, task revision recovery, and the deployment artifact. The native ECS Deploy action was recorded and tested, but Floci rejected it. The evidence separates the pipeline execution, successful CodeBuild job, manual revision registration and observed task bytes. It also distinguishes the blue/green scaffold from a real CodeDeploy traffic shift.

See the [five exercises](exercises.md), [review answers](../../notes/lab-12-notes.md), and the local assessment and release audit under `outputs/`.
