# shouldirun

[![CI](https://github.com/c-hickling/shouldirun/actions/workflows/ci.yml/badge.svg)](https://github.com/c-hickling/shouldirun/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/shouldirun)](https://pypi.org/project/shouldirun/)
[![Python](https://img.shields.io/pypi/pyversions/shouldirun)](https://pypi.org/project/shouldirun/)

Tell your CI pipeline which components of a monorepo changed, including the ones affected through shared code, so it only builds, tests and deploys those. Works with Azure Pipelines and GitHub Actions.

## Why

Azure Pipelines can filter whole pipelines by path, but not individual jobs. GitHub Actions path filters can't see that `services/api` depends on `libs/shared`. So teams write a `git diff` script, and it usually compares against the wrong commit: the previous commit instead of everything in the push, or nothing at all on a shallow clone. Shared code is ignored, and the pipeline quietly skips work it should have done.

`shouldirun` reads a small config that maps paths to components and declares their dependencies. It works out the right base commit for the CI event, and prints which components are affected and why. When it can't be sure, it builds everything rather than guess.

## Quick start

```bash
pip install shouldirun
```

Add `shouldirun.yaml` at the repository root:

```yaml
version: 1

global_triggers:            # a change here affects every component
  - uv.lock
  - .github/workflows/**

components:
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

Check it, then see what your branch affects:

```console
$ shouldirun validate
/home/me/repo/shouldirun.yaml is valid (4 components)

$ shouldirun changed
┏━━━━━━━━━━━┳━━━━━━━━━━┳━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┓
┃ Component ┃ Affected ┃ Reason                       ┃
┡━━━━━━━━━━━╇━━━━━━━━━━╇━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━┩
│ shared    │ ✓        │ changed: libs/shared/util.py │
│ api       │ ✓        │ depends on shared            │
│ worker    │ ✓        │ depends on shared            │
│ web       │ -        │                              │
└───────────┴──────────┴──────────────────────────────┘
1 changed file, 3 of 4 components affected
base 8c0a243 (local: merge-base with origin/main), head 6acae69

$ shouldirun graph
shared
api -> shared
worker -> shared
web
```

Locally, `shouldirun changed` compares `HEAD` with its merge base on `origin/main`, so it shows what a pull request from your branch would run. Use `shouldirun changed --files path/a --files path/b` to try the config on any list of paths, without git.

## CI integration

Both CI systems clone shallowly by default. `shouldirun` needs history to find the base commit, so fetch all of it.

### GitHub Actions

A detect job whose outputs gate later jobs or feed a matrix:

```yaml
jobs:
  detect:
    runs-on: ubuntu-latest
    outputs:
      components: ${{ steps.gate.outputs.components }}   # JSON list, e.g. ["api","worker"]
      api: ${{ steps.gate.outputs.api }}                  # "true" / "false" per component
    steps:
      - uses: actions/checkout@v7
        with:
          fetch-depth: 0
      - run: pip install shouldirun && shouldirun changed --format github
        id: gate

  test:
    needs: detect
    if: needs.detect.outputs.components != '[]'
    runs-on: ubuntu-latest
    strategy:
      matrix:
        component: ${{ fromJSON(needs.detect.outputs.components) }}
    steps:
      - run: echo "test ${{ matrix.component }}"
```

| Event | Compared against |
| --- | --- |
| `pull_request`, `pull_request_target` | The PR's base commit (via the merge base) |
| `push` | The commit before the push, so every commit in it counts |
| `push` of a new branch | The merge base with `origin/<default_branch>` |
| `merge_group` | The merge group's base commit |
| anything else (`workflow_dispatch`, `schedule`, …) | Unknown: see [fallback](#when-the-base-is-unknown) |

The `--format github` output also adds the table to the job summary.

### Azure Pipelines

One output variable per component. On pushes, the base is the last successful build of the pipeline on that branch, looked up with the pipeline's own token, so batched pushes and failed builds are handled correctly. Map the token into the step:

```yaml
jobs:
  - job: Detect
    steps:
      - checkout: self
        fetchDepth: 0
      - script: pip install shouldirun && shouldirun changed --format azure
        name: gate
        env:
          SYSTEM_ACCESSTOKEN: $(System.AccessToken)

  - job: TestApi
    dependsOn: Detect
    condition: eq(dependencies.Detect.outputs['gate.api'], 'true')
    steps:
      - script: pytest services/api
```

Every component gets a variable set to `true` or `false`. There are also `any` (`true` if anything is affected) and `affected` (a JSON list).

| `Build.Reason` | Compared against |
| --- | --- |
| `PullRequest` | The target branch (via the merge base) |
| anything else | The source commit of the last successful build of this pipeline on this branch |

### When the base is unknown

If the base can't be determined (no successful build yet, the token isn't mapped, an event with no base), every component is marked affected with reason `fallback` and a warning, and the exit code is `0`. The pipeline over-builds, but never under-builds. Set `settings.on_unknown_base: error` to fail with exit code `2` instead.

This repository uses `shouldirun` on itself: see [`shouldirun.yaml`](https://github.com/c-hickling/shouldirun/blob/main/shouldirun.yaml), [`dogfood.yml`](https://github.com/c-hickling/shouldirun/blob/main/.github/workflows/dogfood.yml) and [`azure-pipelines.yml`](https://github.com/c-hickling/shouldirun/blob/main/azure-pipelines.yml).

## Config reference

| Field | Type | Rules |
| --- | --- | --- |
| `version` | int | Required. Must be `1`. |
| `settings.default_branch` | string | Default `main`. Used for local runs and new-branch pushes. |
| `settings.on_unknown_base` | `all` or `error` | Default `all`. See [fallback](#when-the-base-is-unknown). |
| `global_triggers` | list of patterns | Default empty. A matching change affects every component. |
| `components` | map of name to component | At least one. |
| `components.<name>.paths` | list of patterns | At least one. The files this component owns. |
| `components.<name>.ignore` | list of patterns | Default empty. Removed from this component's `paths` matches. |
| `components.<name>.depends_on` | list of names | Default empty. A change to a dependency affects this component too. |

A full example with every field:

```yaml
version: 1

settings:
  default_branch: main
  on_unknown_base: all        # or: error

global_triggers:
  - azure-pipelines.yml

components:
  shared:
    paths: ["libs/shared/**"]
  api:
    paths: ["services/api/**"]
    ignore: ["services/api/**/*.md"]
    depends_on: [shared]
```

**Patterns** use gitignore syntax, with one difference: every pattern is anchored to the repository root. `uv.lock` matches only the root `uv.lock`; write `**/uv.lock` to match it at any depth. `dir/**` matches everything under `dir/`, and `dir/*` matches only its direct children. Use `ignore` to exclude files; `!` negation isn't supported. Paths are always relative to the repository root, wherever you run the command from.

A changed file can belong to several components. A file that matches no component and no global trigger is **unowned**: it's listed in the output and affects nothing.

**Validation.** Every command checks the config first and exits with `1` on: unknown keys (which catches typos like `depend_on`), wrong types, missing fields, a `depends_on` naming an unknown component, and dependency cycles (shown as, for example, `api -> shared -> api`). `shouldirun validate` also warns about patterns and global triggers that match no tracked file, and components whose `ignore` removes every file. `--strict` turns those warnings into errors.

**Component names** must match `^[a-z][a-z0-9_]*$`, because they become CI variable names. `any`, `affected` and `components` are reserved for the summary outputs.

## CLI reference

```text
shouldirun changed  [--format table|json|azure|github] [--base REF | --files PATH... | --all] [--config PATH]
shouldirun validate [--strict] [--config PATH]
shouldirun graph    [--config PATH]
shouldirun --version
```

- `--config` defaults to `shouldirun.yaml` at the repository root (or in the current directory, outside a repository).
- `--files` can be repeated, and each value may hold several newline-separated paths, so `--files "$(git diff --name-only main)"` works.

**How the base commit is chosen** by `shouldirun changed`, first match wins:

1. `--files` or `--all`: no base; git isn't used. `--all` marks every component affected.
2. `--base REF`: compare with the merge base of `REF` and `HEAD`.
3. In CI (`GITHUB_ACTIONS` or `TF_BUILD` is set): from the event, as described under [CI integration](#ci-integration).
4. Locally: the merge base with `origin/<default_branch>`, or `<default_branch>` without a remote.

`--files`, `--all` and `--base` can't be combined. The chosen base and how it was chosen are always shown.

**Output formats:**

- `table` (default): a table on stderr, as in the quick start.
- `json`: stable and versioned, on stdout. Reasons have `kind` `direct` or `global` (with `files`), `dependency` (with `via`), `forced`, or `fallback` (with `why`).

  ```json
  {
    "schema_version": 1,
    "base": {"sha": "8c0a243…", "source": "local: merge-base with origin/main"},
    "head": "6acae69…",
    "changed_files": ["libs/shared/util.py", "README.md"],
    "unowned_files": ["README.md"],
    "affected": ["shared", "api", "worker"],
    "components": {
      "shared": {"affected": true, "reasons": [{"kind": "direct", "files": ["libs/shared/util.py"]}]},
      "api": {"affected": true, "reasons": [{"kind": "dependency", "via": "shared"}]},
      "worker": {"affected": true, "reasons": [{"kind": "dependency", "via": "shared"}]},
      "web": {"affected": false, "reasons": []}
    }
  }
  ```

- `azure`: `##vso[task.setvariable …;isOutput=true]` lines for each component, `any` and `affected`.
- `github`: writes each component, `any` and `components` (a JSON list) to `$GITHUB_OUTPUT`, and a summary to `$GITHUB_STEP_SUMMARY`.

**Exit codes:**

| Code | Meaning |
| --- | --- |
| `0` | Success, whether or not anything is affected |
| `1` | Config or usage error |
| `2` | Git or base-commit error |
| `3` | Unexpected internal error (please [report it](https://github.com/c-hickling/shouldirun/issues)) |

## Troubleshooting

- **"the clone is shallow, so the base commit is probably missing":** set `fetch-depth: 0` on `actions/checkout`, or `fetchDepth: 0` on the Azure `checkout` step.
- **Azure: "map the pipeline token into the step":** add `env: { SYSTEM_ACCESSTOKEN: $(System.AccessToken) }` to the step that runs `shouldirun`. Without it, every push falls back to building everything.
- **"could not determine the base commit … marking every component affected":** this is the [fallback](#when-the-base-is-unknown). The message says why. On Azure, the first build of a branch always does this, because there's no earlier successful build.
- **`pull_request_target`: "HEAD is not the pull request head":** this event checks out the base branch, so there's nothing to compare. Check out `${{ github.event.pull_request.head.sha }}` (with `fetch-depth: 0`) before running `shouldirun`.
- **My local changes aren't listed:** only committed changes are compared (`base...HEAD`). Commit first, or pass the paths with `--files`.
- **"not inside a git repository", or git reports "dubious ownership":** run inside the repository's checkout. In a container where the checkout belongs to another user, run `git config --global --add safe.directory "$PWD"` first.
- **Git version:** git 2.28 or newer is needed.

## Comparison

- **[dorny/paths-filter](https://github.com/dorny/paths-filter)** gives GitHub Actions path filters. It's GitHub-only and has no dependency graph, so a change to shared code doesn't reach the components that use it.
- **[JensDll/should-run](https://github.com/JensDll/should-run)** is a reusable GitHub workflow where each project is a directory. It has no dependency graph.
- **Nx, Turborepo, Pants and Bazel** are build systems with affected-detection built in. If you already use one, use its detection. `shouldirun` is for repositories that don't want to adopt a build system just to skip CI jobs.

## Development

```bash
uv sync
uv run pre-commit install
uv run pytest
uv run shouldirun --version
```

Design notes are in [docs/design.md](https://github.com/c-hickling/shouldirun/blob/main/docs/design.md), and the changes in each release are in [CHANGELOG.md](https://github.com/c-hickling/shouldirun/blob/main/CHANGELOG.md).

## License

[MIT](https://github.com/c-hickling/shouldirun/blob/main/LICENSE)
