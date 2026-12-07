# shouldirun: Technical Design

Status: draft · Last updated: 2026-12-07

## 1. Summary

`shouldirun` is a Python CLI for CI pipelines in monorepos. It works out which **components** changed since the right base commit, including components affected only through shared dependencies, and emits the result in a form the CI system can gate jobs on. It supports Azure Pipelines and GitHub Actions.

**The problem.** Azure Pipelines can filter whole pipelines by path, but it has no job-level path filter. GitHub Actions has a similar gap: `paths:` works per workflow, not per job. Teams fill the gap with one-off `git diff` scripts. Those scripts usually:

- diff against the wrong commit (`HEAD~1`), which misses batched pushes and multi-commit pushes;
- ignore shared code, so a change in `libs/shared` doesn't rebuild the services that use it;
- break on shallow clones, force pushes and the first build on a new branch.

`shouldirun` replaces those scripts with one tested tool and one declarative config file.

## 2. Goals, non-goals, anti-goals

#### Goals

- Correct base-commit selection on both CI systems, for both PRs and pushes, including batched pushes.
- Dependency-aware: a change to a component marks every component that depends on it, transitively.
- One plain YAML config with fast, clear validation errors.
- First-class output for Azure Pipelines (output variables) and GitHub Actions (step outputs plus a JSON list for matrices), along with JSON and a human-readable table.
- Explains itself: every affected component carries the reason it's affected.
- Small and quick to install, since it runs at the start of every pipeline.

#### Non-goals

- Running builds, caching build outputs, or scheduling work (that's Bazel, Nx, Pants and Turborepo territory).
- CI systems other than Azure Pipelines and GitHub Actions in v1. The design keeps the CI layer pluggable so others can be added later.
- Language-aware dependency discovery in v1. `depends_on` is written by hand (see Phase 5).

#### Anti-goals (would make it a failure even if it "works")

- **Silently under-reporting.** Skipping a component that did change is far worse than building one that didn't. When the tool can't be sure, it fails safe and marks everything affected, and it says so loudly.
- Needing a service, a database or a persistent state file. Everything comes from git, the CI environment and, on Azure, one REST call using the token the pipeline already has.
- A config format that needs a manual to read.

## 3. Concepts

| Term | Meaning |
| --- | --- |
| **Component** | A named unit the pipeline builds, tests or deploys (e.g. `api`). Defined by path patterns. |
| **Changed file** | A path that differs between the base commit and `HEAD`. This includes added, modified and deleted files, and both sides of a rename. |
| **Directly affected** | A component that owns at least one changed file. |
| **Dependency-affected** | A component that depends, directly or transitively, on an affected component. |
| **Global trigger** | A pattern that, when matched by any changed file, marks every component affected (e.g. the pipeline YAML or a lockfile). |
| **Base commit** | The commit `HEAD` is compared against. How it's chosen is the hardest part of the tool (§6). |
| **Reason** | Why a component is affected: `direct`, `dependency`, `global`, `forced` or `fallback`. |

## 4. Config file

### 4.1 Location

`shouldirun.yaml` at the repository root by default, or `--config <path>`. Patterns are always relative to the **repository root** (`git rev-parse --show-toplevel`), not the current directory. When `--files` is used outside a git repo, patterns are relative to the config file's directory.

### 4.2 Schema (version 1)

```yaml
version: 1

settings:                      # optional; defaults shown
  default_branch: main         # used for local runs and new-branch pushes
  on_unknown_base: all         # all | error   (see §6.5)

global_triggers:               # optional
  - azure-pipelines.yml
  - .github/workflows/**
  - uv.lock

components:                    # required, at least one
  shared:
    paths: ["libs/shared/**"]

  api:
    paths: ["services/api/**"]
    depends_on: [shared]

  worker:
    paths: ["services/worker/**"]
    depends_on: [shared]

  web:
    paths: ["apps/web/**"]
    ignore: ["apps/web/**/*.md"]
```

| Field | Type | Rules |
| --- | --- | --- |
| `version` | int | Required. Must be `1`. |
| `settings.default_branch` | str | Default `main`. |
| `settings.on_unknown_base` | `all` \| `error` | Default `all`. |
| `global_triggers` | list[pattern] | Default empty. |
| `components` | map[name → component] | At least one entry. |
| `components.<n>.paths` | list[pattern] | At least one pattern. |
| `components.<n>.ignore` | list[pattern] | Default empty. Applied after `paths`, for this component only. |
| `components.<n>.depends_on` | list[name] | Default empty. Every name must exist. No self-references, no cycles. |

Component names must match `^[a-z][a-z0-9_]*$`. They become CI variable names, so this keeps them safe in Azure expressions and GitHub output keys without escaping. Unknown keys anywhere are an error (Pydantic `extra="forbid"`), which catches typos like `depend_on`.

### 4.3 Pattern semantics

Patterns use gitignore-style matching via `pathspec` (`gitwildmatch`), with one deliberate difference: **every pattern is anchored to the repo root.** In plain gitignore, `uv.lock` matches `uv.lock` at any depth. Here it matches only the root file. Write `**/uv.lock` to match at any depth. The loader prefixes `/` to any pattern that doesn't already start with `/` or `**/`. This removes the most common surprise in path filters.

- `dir/**` matches everything under `dir/`. `dir/*` matches direct children only.
- A changed file may match several components, and all of them are directly affected.
- A changed file that matches no component and no global trigger is **unowned**. It is listed in the output for visibility and affects nothing.

### 4.4 Validation

Loading fails fast with an exit code of `1` and a message naming the field and the problem:

- schema errors (types, missing fields, unknown keys, bad names);
- `depends_on` referencing an unknown component;
- dependency cycles, reported as the full cycle, e.g. `api -> shared -> api`.

`shouldirun validate` runs the checks above, plus checks that need the repo:

- a `paths` pattern that matches no tracked file (`git ls-files`) → warning;
- a component whose `ignore` removes every file its `paths` match → warning;
- a global trigger that matches no tracked file → warning.

`validate --strict` turns warnings into errors (exit `1`), for use in the repo's own CI.

## 5. Detection algorithm

The core is a pure function with no git or environment access, which makes it easy to test exhaustively:

```python
def detect(config: Config, changed_files: Sequence[str]) -> Detection
```

1. **Normalize** paths to POSIX and repo-relative, and drop duplicates.
2. **Global triggers.** If any file matches a global trigger, every component is affected with reason `global(files=[…])`. Steps 3–4 still run so the output can show direct reasons too.
3. **Direct matching.** For each component, collect the changed files that match `paths` and don't match `ignore`. A non-empty set means the component is directly affected with reason `direct(files=[…])`.
4. **Dependency expansion.** Build the reverse graph (`shared → {api, worker}`). Breadth-first search from every directly affected component. Each newly reached component gets reason `dependency(via=<the component it was reached from>)`. Cycles can't occur because validation already rejected them. The BFS still keeps a visited set.
5. **Assemble** a `Detection`: per-component `affected` and `reasons`, the ordered list of affected names (in config order, so output is stable), the unowned files, and the inputs (base, head, file list) for traceability.

`--all` skips steps 2–4 and marks everything affected with reason `forced`. The fallback described in §6.5 marks everything with reason `fallback(why=…)`.

## 6. Base-commit resolution

This is the part that most hand-rolled scripts get wrong, so it is explicit and well tested.

### 6.1 Order of precedence

`--files`, `--all` and `--base` are mutually exclusive (using more than one is a usage error, exit `1`), because quietly preferring one would drop the others: `--files x --all` would under-build. Without any of them, the base comes from CI detection or the local default.

1. `--files a --files b`: skip git entirely. No base is involved.
2. `--all`: no diff needed.
3. `--base <ref>`: use the ref as given.
4. **CI auto-detection** (§6.2–6.3), based on environment variables.
5. **Local run:** the merge base of `HEAD` and `origin/<default_branch>`, or `<default_branch>` if there is no remote. This shows what a PR from the current branch would trigger.

The chosen base and *how* it was chosen are always reported, e.g. `base 1a2b3c4 (azure: last successful build #482)`.

### 6.2 GitHub Actions (`GITHUB_ACTIONS=true`)

The event payload is read from `GITHUB_EVENT_PATH`.

| Event | Base |
| --- | --- |
| `pull_request`, `pull_request_target` | `pull_request.base.sha` from the payload; diff against the merge base. |
| `push` | `before` from the payload. This covers every commit in the push, including multi-commit pushes. |
| `push` with `before` = `0000…` (new branch) | Merge base with `origin/<default_branch>`. |
| `merge_group` | `merge_group.base_sha`. |
| Anything else (`workflow_dispatch`, `schedule`, …) | Unknown, so §6.5 applies. |

### 6.3 Azure Pipelines (`TF_BUILD=True`)

| `BUILD_REASON` | Base |
| --- | --- |
| `PullRequest` | `SYSTEM_PULLREQUEST_TARGETBRANCH` (e.g. `refs/heads/main`), resolved as `origin/main`; diff against the merge base. |
| `IndividualCI`, `BatchedCI` | The source commit of the **last successful build** of this pipeline on this branch (below). |
| Anything else (`Manual`, `Schedule`, …) | Same as CI: the last successful build. |

**Last successful build lookup.** One REST call:

```text
GET {SYSTEM_COLLECTIONURI}{SYSTEM_TEAMPROJECT}/_apis/build/builds
    ?definitions={SYSTEM_DEFINITIONID}
    &branchName={BUILD_SOURCEBRANCH}
    &statusFilter=completed
    &resultFilter=succeeded
    &$top=1
    &queryOrder=finishTimeDescending
    &api-version=7.1
Authorization: Bearer {SYSTEM_ACCESSTOKEN}
```

The response's `sourceVersion` is the base.

- `SYSTEM_ACCESSTOKEN` isn't exposed to scripts by default. The user maps it with `env: { SYSTEM_ACCESSTOKEN: $(System.AccessToken) }`. If it's missing, the tool reports exactly which line to add and then applies §6.5.
- No successful build yet (the first run on a branch) → §6.5. Building everything on the first run is the right answer anyway.
- The HTTP client is `urllib.request` from the standard library, with a 10-second timeout and one retry. This avoids adding a dependency for one call.
- Only `succeeded` counts. `partiallySucceeded` is treated as not green. This is conservative and in line with §2.

### 6.4 Git operations

- Changed files: `git diff --name-only -z --no-renames <base>...HEAD`. `--no-renames` makes a move from `services/api/x` to `services/worker/x` show up as a delete plus an add, so **both** components are affected. The three-dot form diffs against the merge base, which is correct for PRs and harmless for pushes, where the base is an ancestor.
- Before diffing, `git cat-file -e <base>^{commit}` checks that the base exists locally. If it doesn't, the clone is almost certainly shallow. The error says so and shows the `fetchDepth: 0` or `fetch-depth: 0` fix.
- If the base isn't an ancestor of `HEAD` (after a force push), the merge base still gives a sensible diff. The tool warns and carries on.
- All git calls go through one small `Git` class that wraps `subprocess.run` with a list of arguments, no shell, and stderr captured into error messages.

### 6.5 When the base is unknown

`settings.on_unknown_base` decides what happens:

- `all` (default): mark every component affected with reason `fallback(why=…)`, print a warning, and exit `0`. The pipeline over-builds, but never under-builds.
- `error`: exit `2` with the reason. This is for teams who would rather fix the pipeline setup than pay for a full build.

There is deliberately no `previous-commit` option, because that is the silent under-reporting the tool exists to prevent.

## 7. CLI

```text
shouldirun changed  [--format table|json|azure|github] [--base REF] [--files F]... (repeatable) [--all] [--config PATH]
shouldirun validate [--strict] [--config PATH]
shouldirun graph    [--format text|mermaid] [--config PATH]
```

- **Streams:** machine output goes to stdout, logs and warnings to stderr. For `azure`, the `##vso` lines and warnings (`##vso[task.logissue type=warning]…`) both go to stdout, because that is where the agent reads them.
- **Exit codes:** `0` success (whether or not anything is affected), `1` config or usage error, `2` git or base-resolution error, `3` unexpected internal error.
- `--verbose` prints the resolved base, the full changed-file list and each reason chain.

## 8. Output formats

All formats are rendered from the same `Detection` object.

**table** (default, uses Rich): one row per component with columns for component, affected (✓/–) and reason, e.g. `dependency via shared`. Below the table: the base, the head, the number of changed files and any unowned files.

**json** (stable, versioned):

```json
{
  "schema_version": 1,
  "base": {"sha": "1a2b3c4…", "source": "github:push.before"},
  "head": "9f8e7d6…",
  "changed_files": ["libs/shared/util.py"],
  "unowned_files": [],
  "affected": ["shared", "api", "worker"],
  "components": {
    "shared": {"affected": true, "reasons": [{"kind": "direct", "files": ["libs/shared/util.py"]}]},
    "api":    {"affected": true, "reasons": [{"kind": "dependency", "via": "shared"}]},
    "web":    {"affected": false, "reasons": []}
  }
}
```

**azure:** one output variable per component, set for **every** component, so `false` is explicit and conditions never compare against an empty string. There are also two summary variables:

```text
##vso[task.setvariable variable=shared;isOutput=true]true
##vso[task.setvariable variable=api;isOutput=true]true
##vso[task.setvariable variable=web;isOutput=true]false
##vso[task.setvariable variable=any;isOutput=true]true
##vso[task.setvariable variable=affected;isOutput=true]["shared","api","worker"]
```

Usage: `condition: eq(dependencies.Detect.outputs['gate.api'], 'true')`.

The names `any`, `affected` and `components` are reserved (they are output names in one CI system or the other), so the validator rejects components with those names.

**github:** appended to `$GITHUB_OUTPUT`. It is an error if the variable is unset.

```text
shared=true
api=true
web=false
any=true
components=["shared","api","worker"]
```

`components` is compact JSON for `fromJSON()` in a matrix. A Markdown version of the table is also appended to `$GITHUB_STEP_SUMMARY` when that variable is set.

## 9. Architecture

```text
src/shouldirun/
├── cli.py            # Typer app; parses args, wires everything, maps exceptions to exit codes
├── config.py         # Pydantic models, YAML loading, anchoring, cycle detection
├── matching.py       # compiled PathSpecs per component; file → components
├── engine.py         # detect(config, files) -> Detection   (pure)
├── model.py          # Detection, ComponentResult, Reason, BaseRef dataclasses
├── git.py            # Git wrapper: diff, merge-base, cat-file, ls-files, toplevel
├── ci/
│   ├── __init__.py   # detect_environment() -> Environment; resolve_base(...)
│   ├── github.py     # event-payload base resolution
│   ├── azure.py      # BUILD_REASON handling + REST lookup
│   └── local.py      # default-branch merge base
├── outputs/
│   ├── table.py  json.py  azure.py  github.py
└── errors.py         # ConfigError, GitError, BaseResolutionError → exit codes
```

#### Principles

- `engine.py` and `matching.py` never touch git, the environment or the filesystem. Everything they need is passed in.
- `ci/*` resolvers receive the environment as a `Mapping[str, str]` and an injected HTTP getter. They never read `os.environ` directly, so tests just pass dicts.
- Output formatters take a `Detection` plus a writable stream. Nothing prints directly.

**Dependencies:** `typer` (brings `click` and `rich`), `pydantic>=2`, `pyyaml`, `pathspec`. Nothing else at runtime. Python 3.11–3.14.

## 10. Testing strategy

| Layer | How |
| --- | --- |
| config | Table-driven cases: valid configs, each validation error and its exact message, cycle paths, anchoring rules. |
| matching / engine | Pure unit tests via `detect(config, files)`: multi-owner files, ignore rules, transitive deps, diamond deps, global triggers, unowned files. Property-based tests with Hypothesis for expansion (the result is closed under reverse dependencies, and expansion is idempotent). |
| git | A pytest fixture that builds throwaway repos in `tmp_path` with a small DSL (`repo.commit({"a.txt": "x"})`, `repo.branch()`, `repo.merge()`). Covers renames, deletes, force pushes, missing bases and shallow clones (`git clone --depth 1` from the fixture). |
| ci | Resolvers tested with dict environments and fake event JSON. The Azure HTTP getter is stubbed for success, no builds, 401 and timeout. |
| outputs | Snapshot tests of each format for a fixed `Detection`. |
| cli | Typer `CliRunner` end to end against a fixture repo: exit codes, stdout/stderr split. |
| real CI | The repo's own workflows run the tool on `examples/monorepo` (dogfooding). Azure is checked against a free Azure DevOps project, using the manual checklist in Phase 3. |

Coverage gate: 90% line and branch coverage, enforced in CI.

## 11. Prior art and positioning

- **`dorny/paths-filter`** (GitHub Action): per-job path filters on GitHub only. No dependency graph and no Azure support.
- **Nx, Turborepo, Pants, Bazel:** full build systems that do affected-detection as one feature among many. They're heavy to adopt just for CI gating.
- **`JensDll/should-run`:** a small workflow with a similar name. The README should explain the difference.

Positioning: *one YAML file and one CLI call, dependency-aware, correct base selection, and works on Azure Pipelines.* These comparisons need checking against current versions before they go into the README.

## 12. Phases

Each phase ends with something working, merged to `main` and green in CI.

### Phase 0: Foundations

- uv project with a `src/` layout, `pyproject.toml`, a console-script entry point, and a `--version` that works.
- Ruff (lint and format), mypy `--strict`, pre-commit, LICENSE (MIT).
- GitHub Actions `ci.yml`: lint, type check, and pytest on 3.11–3.14 with the coverage gate.
- Check that the name is free on PyPI.

**Done when:** `uv run shouldirun --version` works and CI is green on a placeholder test.

### Phase 1: Core engine

- `config.py` with the full schema, anchoring, validation and cycle detection.
- `matching.py`, `engine.py`, `model.py`.
- CLI: `changed --files …` with `table` and `json` output, `validate` (config-only checks), and `graph --format text`.

**Done when:** `shouldirun changed --files libs/shared/x.py` on the example config shows `shared`, `api` and `worker` with correct reasons, and the engine and config layers are at or above 95% coverage.

### Phase 2: Git and local runs

- `git.py` and the temp-repo test DSL.
- Base precedence: `--base`, the local default-branch merge base, and `--all`.
- Shallow-clone detection and its error message, plus `--no-renames` behaviour.
- `validate` repo checks (patterns matching no tracked files) and `--strict`.

**Done when:** running `shouldirun changed` on a feature branch of a real repo gives the right answer with no flags.

### Phase 3: CI integration

- `ci/github.py`: every event in §6.2, plus `github` output and the step summary.
- `ci/azure.py`: PR and CI handling, the REST lookup, the missing-token message, plus `azure` output.
- `on_unknown_base` handling.
- A root `shouldirun.yaml` describing this repository, plus a `dogfood.yml` workflow that runs the tool on the repo's own changes and gates jobs on the result. (Planned against `examples/monorepo/`, but patterns are relative to the repo root (§4.1), so a nested config can't match its own files; dogfooding on the real repo also exercises real diffs.)
- **Azure manual checklist**, run in a free Azure DevOps project: a PR build, a single push, a batched push (with `batch: true`, push 3 commits quickly), the first build on a new branch, and a missing-token warning. Record the results in `docs/azure-verification.md`.

**Done when:** both the GitHub and Azure example pipelines skip and run the right jobs for each scenario on the checklist.

### Phase 4: Release v0.1.0

- README: the problem, a 60-second quick start, both CI examples, a config reference, troubleshooting (shallow clones, the token), and how it compares to other tools.
- `release.yml`: build and publish to PyPI on a `v*` tag, using trusted publishing (no API token stored).
- CHANGELOG, then tag `v0.1.0`.

**Done when:** `pip install shouldirun` in a clean environment works, and the README's examples run as written.

### Phase 5: After v0.1 (pick in this order)

1. Packaged GitHub Action (`uses: c-hickling/shouldirun@v1`), so users can skip `pip install`. This is the most visible improvement.
2. A reusable Azure Pipelines template that other repos can reference.
3. `graph --format mermaid` and a graph in the README.
4. `shouldirun schema`: export the config's JSON Schema for editor autocompletion.
5. Python import-based discovery to suggest `depends_on`. This would be a `suggest` command that prints proposals and never changes the config silently.
6. More CI systems (GitLab CI, Jenkins) behind the same `ci/` interface.

## 13. Decisions and open items

**Decided in this design** (revisit if wrong):

- The Azure push base is the last successful build, via REST, **in v1**. This is what makes batched pushes correct.
- Unknown base → everything affected by default. There is no "previous commit" mode.
- Patterns are anchored to the repo root.
- Renames count as both a delete and an add.
- Only `succeeded` Azure builds count as green.
- Component names are `^[a-z][a-z0-9_]*$`, and `any`, `affected` and `components` are reserved.

**Open, to settle during the build:**

- Does Azure's PR merge-commit checkout ever leave `origin/<target>` unfetched with `fetchDepth: 0`? Check this on the Phase 3 checklist.
- Should `changed` gain `--fail-if-none` for pipelines that want a non-zero exit when nothing is affected? Wait for real demand.
