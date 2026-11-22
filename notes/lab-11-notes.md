# Lab 11 review notes

**Support path A.** Floci accepted the CodeBuild project and CodePipeline configuration. The installed build could execute Docker-backed standalone builds, but its pipeline integration could not give the CODEPIPELINE project the Source action ZIP.

## 1. Green pipeline and unchanged deployment

The build may have run tests against `dist/` but packaged the wrong files, for example by setting the artifact base directory to the source root. I would list the downloaded ZIP with `unzip -l` and see whether the artifact contains built files at its root. A successful build may also have been configured to use a separate source or look in the wrong subdirectory, so it never took the intended change from the S3 ZIP. I would list the exact downloaded source revision using `unzip -l source.zip` and check that `VERSION` and `buildspec.yml` are at the root. In this lab there is a third simple explanation for an unchanged deployed app: the pipeline has only Source and Build stages.

## 2. Why the source bucket is versioned

An execution must be able to name the precise source bytes associated with it after another upload overwrites the same key. The bucket, key and S3 VersionId form that reference. A key or an ETag read after the fact is not a substitute for recording the version selected at execution time.

## 3. Why PassRole is separate

Permission to create a project authorizes editing the project configuration. PassRole authorizes naming an identity that the service can use on the caller's behalf. Without a separate check, a project creator could select a more privileged service role and run work under its permissions. Here the policy identifies one specific role and constrains `iam:PassedToService` to CodeBuild.

## 4. Why two roles

CodePipeline needs to exchange artifacts and start and observe one build. Build commands need limited S3 access and their own log streams. Separating the roles keeps the orchestration permissions out of application code and makes policy review and log attribution clearer. The strongest cost is operational: two trust relationships and two policies are easier to misconfigure than one, and changes such as a new output prefix may require coordinated updates. The separate scopes are justified here because source-controlled build commands have a different trust boundary from pipeline orchestration.

## 5. Which heredoc expands

A quoted outer `<< 'BUILDSPEC'` preserves expressions such as `$SERVICE_NAME` and `${IMAGE_URI:-...}` in the buildspec. An unquoted outer delimiter can expand them in the authoring shell, yielding an incorrect but parseable file. An inner unquoted `<< META` is appropriate when emitting metadata inside the build: quoting it would write the names of the variables into the artifact, potentially as valid JSON. An unquoted `<< EOF` for the environment handoff resolves the IDs when the file is written. Quoting it leaves commands or variables for a future shell, which can resolve against changed state without reporting an error. This implementation uses Python to serialize the metadata and environment file while maintaining the same distinction between authoring and execution.

## 6. When early validation pays off

A duplicated check can be removed if a single authoritative validation runs just as early, covers the same inputs and fails with equivalent feedback. A deploy stage may only catch the problem after a container has been built and pushed, or when ECS tries to attach a task to the service. A typo in the target container or port costs very little to catch before producing the artifact.

## 7. Auditing a release

I would present the r4 source ZIP and version ID, the execution's Source action revision, the execution's Build action ID, and the downloaded artifact from that exact CodeBuild job. The artifact release marker and metadata show which release was built. The weakest link is repository provenance: a manually packed versioned object does not prove by itself that the ZIP matches a particular repository commit. In this Floci run, the Build project downloaded the artifact store's source key directly and the build did not export the resolved S3 version, adding an execution-time race if another upload occurred. I serialized each trial and matched the pipeline revision, release and build ID. A production workflow should also attach a trusted commit identifier and source digest.

## Role and release observations

- The CodeBuild role's explicit deny applies to all S3 actions on both the student-records bucket and its objects, even if a later allow is added to the same principal.
- The source-account condition guards the account boundary. The source-ARN condition permits only the named enrolment and results projects in that account, narrowing which service resource can use the shared execution role.
- At the r5 checkpoint the source key had four versions, including the extra r4 upload from the handoff troubleshooting. The expected `BuildOutput/` prefix had zero keys. The successful fallback builds wrote job-numbered ZIPs at the artifact bucket root. A source upload and a build output represent different things: multiple executions can read one source revision, while some uploads never yield a successful execution.
