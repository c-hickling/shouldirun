# shouldirun

A Python CLI that tells a CI pipeline which components of a monorepo changed — including components affected through shared dependencies — so the pipeline only builds, tests and deploys those.

Supports Azure Pipelines and GitHub Actions.

> **Status:** early development. See [docs/design.md](docs/design.md) for the design and roadmap.

## Usage

From a branch in a repo with a `shouldirun.yaml` at its root (see [examples/monorepo](examples/monorepo/shouldirun.yaml)):

```bash
shouldirun changed                       # what a PR from this branch would affect
```

## CI integration

Both CI systems shallow-clone by default; `shouldirun` needs history to diff, so fetch all of it.

**GitHub Actions:** a detect job whose outputs gate later jobs or feed a matrix.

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

**Azure Pipelines:** one output variable per component. On pushes, the base is the last successful build of the pipeline, looked up with the pipeline's own token, so batched pushes are handled correctly. Map the token into the step:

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

If the base can't be determined (no successful build yet, the token isn't mapped, an unsupported trigger), every component is marked affected with a warning. Set `settings.on_unknown_base: error` to fail instead.

This repository uses `shouldirun` on itself: see [`shouldirun.yaml`](shouldirun.yaml), [`.github/workflows/dogfood.yml`](.github/workflows/dogfood.yml) and [`azure-pipelines.yml`](azure-pipelines.yml).

## Development

```bash
uv sync
uv run pre-commit install
uv run pytest
uv run shouldirun --version
```
