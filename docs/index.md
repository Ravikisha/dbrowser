# dbrowser

AI browser agent and MCP server that costs a fraction of a cent per task. A small decision model picks each click and a large
model is only the fallback.

Start with the [README](https://github.com/Ravikisha/dbrowser#readme) for install and a demo. These pages go deeper:

- [REST API](api.md): curl examples for tasks, teams, extraction, schedules, workflows, and health.
- [Pluggable decision models](pluggable-decision.md): bring your own small model instead of Gemini Decision 1.
- [Finish verification](finish-verification.md): how a run proves it really finished.
- [Doctor](doctor.md): `dbrowser doctor` and what each check means.
- [Docker](docker.md) and [Releasing](releasing.md).
- [Threat model](threat-model.md): what a hostile web page can and cannot make the agent do.
- [Benchmarks](benchmarks.md): numbers, method and caveats.
