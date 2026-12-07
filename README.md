# shouldirun

A Python CLI that tells a CI pipeline which components of a monorepo changed — including components affected through shared dependencies — so the pipeline only builds, tests and deploys those.

Supports Azure Pipelines and GitHub Actions.

> **Status:** early development. See [docs/design.md](docs/design.md) for the design and roadmap.

## Usage

From a branch in a repo with a `shouldirun.yaml` at its root (see [examples/monorepo](examples/monorepo/shouldirun.yaml)):

```bash
shouldirun changed                       # what a PR from this branch would affect
```

## Development

```bash
uv sync
uv run pre-commit install
uv run pytest
uv run shouldirun --version
```
