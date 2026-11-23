# Project gaps and next steps

| Gap | Evidence and next step |
| --- | --- |
| End-user delivery | The notifier emits a successful metadata/read and summary log. Add a queue-backed delivery path and idempotency keyed by object event version, then test duplicate and failed deliveries. |
| Automatic alarming | The metric alarms read back and accept forced state changes locally. Exercise native evaluation and configure SNS actions in a staging AWS account after testing the silence baseline. |
| Native logs and dashboard | Floci rejected metric filters, Logs Insights and dashboards. Apply and validate the definitions in AWS before relying on extracted metrics or dashboard state operationally. |
| Trace continuity | The Lambda version is Active, but this Floci build rejected X-Ray submission and the callback logged a null trace ID. Verify service graph, sampling rule, and propagation with a known request in AWS. |
| Auditable transcript access | The delivery demonstration concerns object creation. Design a private, auditable path for downloads and validate retention and role controls against registrar requirements. |
| Native CI/CD | The repository records the direct artifact and ECS deployment tests and native pipeline limits. Retry the normal source, build, scan and deploy path in a staging account. |
| Operational separation | Confirm there is a synthetic signal for planned quiet hours, alert destinations are owned, and audit retrieval is tested with the appropriate readers. |
| Historical verifier expectation | Lab 6 expects ECS task definition revision 2. The Lab 12 release moved the service to revision 4, and its verifier passes against that revision. Keep the deployed revision and use Lab 6's remaining checks as historical evidence of the scaling exercise. |
