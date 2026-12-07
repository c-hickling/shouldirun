# Project Scope – shouldirun

Dec 7, 2026 · @Chris H

## Pitch

A Python CLI that tells a CI pipeline which components of a monorepo changed, including components affected through shared dependencies, so the pipeline only builds, tests and deploys those. Name: `shouldirun`.

**The problem.** Azure Pipelines can filter whole pipelines by path, but it has no job-level path filter. Teams end up writing one-off `git diff` scripts that diff against the wrong commit, miss batched pushes, and ignore shared code. GitHub Actions has a similar gap.

## How it works

1. **Pick the base commit.** On a PR, the merge base with the target branch. On a push to main, the last commit that passed CI. Fall back to the previous commit, with a warning.
2. **List changed files** with `git diff --name-only <base>...HEAD`.
3. **Map files to components** using glob patterns from the config file.
4. **Follow dependencies.** If `shared/` changed, mark every component that depends on it as affected, and repeat until nothing new is added.
5. **Apply global triggers.** If a file like the pipeline YAML or the lockfile changed, mark everything as affected.
6. **Emit results** in the format the CI system needs: Azure Pipelines output variables, GitHub Actions outputs, JSON, or a human-readable table.

## Config file

A `shouldirun.yaml` at the repo root, validated with Pydantic so mistakes like unknown components or dependency cycles fail fast with clear errors.

```yaml
version: 1

global_triggers:        # any change here = everything is affected
  - azure-pipelines.yml
  - poetry.lock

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
    ignore: ["apps/web/**/*.md"]   # docs-only changes don't count

  infra:
    paths: ["infra/terraform/**"]
```

## CLI

| Command | What it does |
| --- | --- |
| `shouldirun changed` | Lists affected components and why each one is affected |
| `shouldirun changed --format azure` | Sets an Azure Pipelines output variable per component (`##vso[task.setvariable ...;isOutput=true]`) |
| `shouldirun changed --format github` | Writes outputs to `$GITHUB_OUTPUT`, including a JSON list for matrix jobs |
| `shouldirun changed --format json` | Machine-readable output for other tools |
| `shouldirun graph` | Prints the dependency graph (Mermaid output is a stretch goal) |
| `shouldirun validate` | Checks the config: unknown components, cycles, patterns that match no files |

Useful flags: `--base <ref>` to override the base commit, `--files <list>` to skip git (handy for tests), and `--all` to force everything.

## CI integration

The README should show both of these working. You can also run them as your repo's own CI on an example monorepo in `examples/`, so the tool tests itself.

**Azure Pipelines:** one detect job, with later jobs gated by a condition.

```yaml
jobs:
  - job: Detect
    steps:
      - checkout: self
        fetchDepth: 0
      - script: pip install shouldirun && shouldirun changed --format azure
        name: gate

  - job: TestApi
    dependsOn: Detect
    condition: eq(dependencies.Detect.outputs['gate.api'], 'true')
    steps:
      - script: pytest services/api
```

**GitHub Actions:** a detect job feeding a matrix, so only affected components run.

```yaml
jobs:
  detect:
    runs-on: ubuntu-latest
    outputs:
      components: ${{ steps.gate.outputs.components }}
    steps:
      - uses: actions/checkout@v4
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
      - uses: actions/checkout@v4
      - run: make test COMPONENT=${{ matrix.component }}
```

The `fetchDepth: 0` / `fetch-depth: 0` line matters, because both systems use shallow clones by default and the diff needs history.

## Scope

**MVP (must ship):**

- Config loading and validation (paths, ignores, `depends_on`, global triggers, cycle detection)
- Base-commit selection for PRs and pushes, plus `--base` and `--files` overrides
- Dependency expansion through the graph
- Output formats: table, JSON, Azure Pipelines and GitHub Actions
- 90%+ test coverage, including tests that build throwaway git repos
- Published to PyPI, with a README containing both CI examples

**Stretch goals:**

- A packaged GitHub Action (`uses: c-hickling/shouldirun@v1`) so users don't need `pip install`
- An Azure Pipelines template you can reference from another repo
- `shouldirun graph --format mermaid` so the README can show the graph
- Using the last *successful* pipeline run as the base, via the Azure DevOps or GitHub API
- Automatically finding Python import dependencies, so `depends_on` isn't written by hand

**Out of scope:** build caching, running the builds itself, and other CI systems (GitLab CI, Jenkins). Note these in the README as possible future work.

## Tech stack and repo layout

| Area | Choice | Why |
| --- | --- | --- |
| Packaging | uv + `pyproject.toml` | Modern, fast, and now widely used |
| CLI | Typer + Rich | Clean commands, readable terminal output |
| Config | Pydantic + PyYAML | Validation with clear error messages |
| Globbing | `pathspec` | gitignore-style matching, including `**` |
| Testing | pytest, coverage.py | Fixtures that create temporary git repos |
| Quality | Ruff, mypy (strict), pre-commit | Shows professional habits |
| CI | GitHub Actions | Lint, type check, test on Python 3.11–3.13, publish to PyPI on tag |

```text
shouldirun/
├── src/shouldirun/
│   ├── cli.py          # Typer commands
│   ├── config.py       # Pydantic models + loading
│   ├── git.py          # base-commit selection, diff
│   ├── graph.py        # dependency expansion, cycle detection
│   └── outputs/        # table, json, azure, github
├── tests/
├── examples/monorepo/  # demo repo used in CI
├── .github/workflows/  # ci.yml, release.yml
├── pyproject.toml
└── README.md
```

## Plan

About four focused days across two weekends.

**Weekend 1: core engine**

- [ ] Day 1 morning: repo scaffold with uv, Ruff, mypy, pre-commit, and a GitHub Actions CI that goes green on an empty test
- [ ] Day 1 afternoon: `config.py` with Pydantic models, validation and cycle detection, plus tests
- [ ] Day 2 morning: `graph.py` for file-to-component matching and dependency expansion, plus tests
- [ ] Day 2 afternoon: `git.py` for base-commit selection and diff, tested against temporary git repos

**Weekend 2: CLI, integrations, polish**

- [ ] Day 3 morning: Typer CLI with `changed`, `validate` and `graph`, and the table and JSON outputs
- [ ] Day 3 afternoon: Azure Pipelines and GitHub Actions output formats, plus the `examples/monorepo` demo
- [ ] Day 4 morning: dogfood it by running the tool on the example monorepo in its own CI
- [ ] Day 4 afternoon: README (problem, quick start, both CI examples, config reference), release workflow, tag v0.1.0 and publish to PyPI

**Afterwards:** pick one stretch goal (the packaged GitHub Action is the most visible).

## Open questions

- **Name:** decided: `shouldirun`. Register the PyPI name and GitHub repo before building, and mention in the README how it differs from the small `JensDll/should-run` workflow.
- **Prior art:** check existing tools (e.g. the `dorny/paths-filter` GitHub Action, and Pants' `--changed-since`) and be ready to explain what's different: Azure Pipelines support, dependency expansion and plain YAML config.
- **Base commit on push to main:** is "previous commit" good enough for the MVP, with the last successful run left as a stretch goal?
