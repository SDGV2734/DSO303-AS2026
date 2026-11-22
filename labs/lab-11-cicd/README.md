# Lab 11 — Building a CI/CD Pipeline with AWS CodePipeline and CodeBuild

## Objective

Build a versioned S3 source and artifact store, package the USMS enrolment service, and run a Source → Build pipeline. Trace the source revision to the resulting artifact, diagnose and repair a deliberate build failure, and provide the image-definition file that Lab 12 will use for ECS deployment.

## Environment

The lab used Floci under Docker Desktop with hybrid storage, AWS CLI v2, Python 3, Bash, and Ruby's standard YAML parser for the local buildspec runner. AWS commands targeted `http://localhost:4566` in `us-east-1`, account `000000000000`. All earlier environment files loaded. The local prerequisites returned 16/0 for storage, 20/0 for Lab 05 and 51/0 for Lab 10. Lab 04 showed 37/1 because its older security-group assertion expects direct application ingress, which Lab 05 replaced with ALB ingress.

The probe selected **Path A** because the create/read checks for CodeBuild and CodePipeline succeeded. The API probe does not establish execution fidelity. Floci could not pull the AWS-managed `aws/codebuild/standard:7.0` image. I used `usms-codebuild-local:python3.12`, built from the Python image already installed, and kept the AWS setting in the project template. The local image supports this build. Lab 12's container build will need an image with Docker tooling.

## Implementation and verification

1. I created and tagged `usms-pipeline-artifacts`, enabled versioning, and enabled all four public-access block settings. I uploaded two different bodies to the same probe key, read back both version records, and deleted the two specific probe versions. The final probe listing was empty.
2. I wrote the enrolment portal, health endpoint, configuration and eight smoke checks. The buildspec validates the expected container and port, produces the release page, and emits metadata and the ECS deployment contract. The local runner executed all four phases and produced metadata with `buildId: local`. The packer placed `VERSION` and `buildspec.yml` at the ZIP root.
3. I created a CodeBuild role scoped to the artifact bucket and the two named build log groups. Its explicit deny covers student records. I created a separate pipeline role that can start and observe the enrolment project and pass only the build role to CodeBuild. I created the two-stage pipeline from a JSON template with polling disabled.
4. I built enrolment `r3` and results `r1` as separate standalone CodeBuild jobs. Build `usms-enrolment-build:4` reported 11 successful phases. The explicit `buildspec.yml` setting caused Floci to report success without producing output. Omitting the setting enabled automatic discovery of the root buildspec and produced a ZIP. Floci wrote job-numbered ZIPs at the bucket root. I verified the two standalone ZIPs and copied them to their intended `build/` paths.
5. I switched the enrolment project to `CODEPIPELINE` source and artifacts. Floci accepted a standalone start request even though the handout expected a rejection. The pipeline Source action then recorded the uploaded r4 S3 version, but the native Build action failed in `DOWNLOAD_SOURCE` with `No buildspec found in source or request`. The root-level buildspec was present in the source ZIP.
6. I repeated the runs with the build project temporarily reading and writing S3 directly. CodePipeline started and tracked the real CodeBuild jobs. The r4 and r5 releases succeeded, and the downloaded ZIPs for builds 10 and 11 contained their respective release markers. The action history identified each build ID, which matched the corresponding archive metadata. The Source action recorded the uploaded version, but the Build job read the source key directly and did not populate the resolved source version.
7. I uploaded a temporary archive with the wrong container name. The recorded Build job failed first in `PRE_BUILD` and named the expected and actual values. The corrected r5 ZIP succeeded as build 13. A separate smoke failure in `POST_BUILD` uploaded an artifact whose report recorded `test_status=1`. I restored the project's required `CODEPIPELINE` modes after collecting this evidence.
8. I created the exact-key EventBridge rule, its pipeline target and its narrowly scoped role. The event pattern matched the source object and excluded an unrelated key. S3 accepted and returned the EventBridge notification configuration. Neither a matching S3 upload nor an explicit EventBridge test event started a new execution during the test windows. The final upload used the same bytes as the recovered r5 source.
9. I generated the 26 handoff exports and verified that `imagedefinitions.json` was at the root of the recovered CodeBuild ZIP. The final verifier returned **48 passed, 0 failed**. The named snapshot API returned HTTP 400, so I stopped Floci, verified the fallback archive `~/floci-data-lab-11.tar.gz` and resumed the emulator. The end-of-course cleanup script passed its syntax check and was left unrun.

## Results and screenshots

These are direct macOS Terminal captures. Earlier execution IDs, failure phases and artifact inspections were also displayed from the saved test records.

![Local account and dependency checks](../../screenshots/lab_11/01_environment_and_support.png)

The course account, storage check, dependency totals and API support path.

![Versioned S3 artifact store](../../screenshots/lab_11/02_versioned_artifact_store.png)

Versioning, public access settings, both saved probe versions and an empty live probe listing after cleanup.

![Standalone CodeBuild executions](../../screenshots/lab_11/03_standalone_builds.png)

The two successful standalone jobs, their metadata, and the verified copies under `build/`.

![Pipeline release artifacts](../../screenshots/lab_11/04_pipeline_release_artifacts.png)

The r4 and r5 executions, their S3 Source revisions and their corresponding job-numbered artifacts.

![Failure diagnosis and recovery](../../screenshots/lab_11/05_failure_diagnosis_and_recovery.png)

The native source handoff failure, the deliberate pre-build configuration error, and the corrected execution.

![Report retained after smoke failure](../../screenshots/lab_11/06_failed_build_summary.png)

The failed smoke-test job and the summary retained inside its downloaded ZIP.

![EventBridge rule and target](../../screenshots/lab_11/07_eventbridge_trigger.png)

The exact-key rule and pipeline target, plus the filter test results and the observed delivery gap.

![Lab 12 handoff and verifier](../../screenshots/lab_11/08_lab12_handoff_and_verifier.png)

The image-definition array, recovered artifact location, restored project modes and passing configuration checks.

## Conclusion

The lab demonstrated versioned S3 source uploads, real CodeBuild jobs, pipeline-triggered r4 and r5 builds through the local S3 workaround, and recovery from a deliberately invalid configuration. Floci did not demonstrate the native SourceOutput-to-CodeBuild handoff, standard `BuildOutput/` layout, or automatic EventBridge delivery. Lab 12 inherits the canonical project and pipeline definitions, plus a verified r5 artifact and the exact location of the deployment contract.

- [Independent exercises](exercises.md)
- [Review questions and provenance notes](../../notes/lab-11-notes.md)
