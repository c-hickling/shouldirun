# Azure Pipelines verification checklist

The Azure behaviour in [design §6.3](design.md) can't be exercised from GitHub Actions, so it is checked by hand against a real pipeline. Fill in the **Result** column, with a link to the run, each time the Azure code changes.

**Setup:** create a free Azure DevOps organization and project, then add a pipeline that points at this GitHub repository and uses [`azure-pipelines.yml`](../azure-pipelines.yml). The `Detect` job's log shows the chosen base (`base … (azure: …)`) and the table; later jobs run or are skipped according to the output variables.

| # | Scenario | How | Expected | Result |
| --- | --- | --- | --- | --- |
| 1 | PR build | Open a PR to `main` that changes only `docs/` | Base `azure: PR target origin/main`. `Docs` runs, `TestPackage` is skipped | |
| 2 | Single push | Merge, then push one commit to `main` changing `src/` | Base `azure: last successful build <n>`. `TestPackage` runs | |
| 3 | Batched push | Push 3 commits in quick succession (one changing `docs/`, two changing `src/`), so `batch: true` folds them into one build | One build, whose base is the build before the batch. Both `Docs` and `TestPackage` run (not just the last commit's) | |
| 4 | First build on a new branch | Add the branch to `trigger`, push a new branch with no successful builds | `##vso[task.logissue type=warning]` "no successful build … yet". Every job runs (fallback) | |
| 5 | Token not mapped | Remove the `env: SYSTEM_ACCESSTOKEN` lines from `Detect` and push | Warning that shows the `SYSTEM_ACCESSTOKEN: $(System.AccessToken)` YAML to add, with `;` and line breaks shown as such (not `%3B` or `%0A`). Every job runs (fallback) | |
| 6 | PR checkout fetches the target | Same run as #1: check the log for `origin/main` | The base resolves without a "cannot find origin/main" error (confirms `fetchDepth: 0` fetches the target branch) | |
