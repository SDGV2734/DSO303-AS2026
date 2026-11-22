# Lab 11 independent exercises

## 1. Results service build

The `app-results/` tree has a separate release file and service configuration. I kept `usms-results-build` on its own S3 source and reused `usms-codebuild-role`. The role permits reading this artifact bucket and writing to both projects' named log groups. Build `usms-results-build:3` succeeded. Floci used the bucket-root key `usms-results-build-3.zip` despite the configured `build/` path. Its `build-metadata.json` identifies the release as `results r1`.

## 2. Failure summary

I added a `post_build.finally` block and preserved the smoke test exit status. The local runner executes the block even when commands fail. Floci skipped the block in the first failed-build attempt. I therefore wrote the summary before returning the test failure and kept the `finally` hook for runners that implement it. To check the actual artifact, I used a temporary source copy with a broken health endpoint. Build `usms-enrolment-build:9` failed in `POST_BUILD` and the downloaded `usms-enrolment-build-9.zip` included `build-summary.txt` with `test_status=1`. Inspecting this ZIP proves report retention, while the emulator did not prove the `finally` hook ran.

## 3. Robust configuration and trust

The build parses `service.json` with Python's standard library. A four-space reformatted configuration passed. A port of 8080 failed locally in `pre_build`, naming the expected and actual values. The wrong container also failed in the pipeline-triggered CodeBuild job `usms-enrolment-build:12`. The first failed phase named both `enrolment-api` and `enrolment-api-v2`. Floci also attempted post-build tests after the pre-build failure, producing secondary errors. The project-restricted trust lists both the enrolment and results projects so the shared role remains usable by Exercise 1.

## 4. Exact-key EventBridge trigger

The rule matches `aws.s3` / `Object Created` for the artifact bucket and the exact `source/usms-enrolment-src.zip` key. The target input transformer passes the S3 VersionId as the source revision for `FetchSource`. The target role can only start the named pipeline. The pipeline's own role has a separate job once the execution starts.

This route enables EventBridge notifications on the bucket. It does not require CloudTrail. The alternative route would require an S3 data-event selector and an EventBridge rule for `AWS API Call via CloudTrail`, filtered to writes for the source key. Bucket management events alone do not capture these writes. [AWS S3 source change detection](https://docs.aws.amazon.com/codepipeline/latest/userguide/change-detection-methods.html)

See the report for the observed trigger delivery and `outputs/lab-11-eventbridge.json` for the rule, target, matching tests and execution evidence.

## 5. Deployment artifact

The build reads the container name from `config/service.json`, defaults the image to the inherited nginx placeholder, and supports overriding it through `IMAGE_URI`. The eighth smoke check validates the single-entry array. The successful recovered pipeline's Build action references `usms-enrolment-build:13`. Its downloaded output is `s3://usms-pipeline-artifacts/usms-enrolment-build-13.zip`, with `imagedefinitions.json` at the root. The object contains:

```json
[{"name":"enrolment-api","imageUri":"public.ecr.aws/nginx/nginx:stable-alpine"}]
```

The handoff in `outputs/lab-11-lab08b-readiness.txt` records the artifact and source revision. The project is restored to CODEPIPELINE for Lab 12. The current Floci image requires the documented workaround to execute the build and does not populate the standard BuildOutput prefix.
