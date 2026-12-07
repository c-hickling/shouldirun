# shouldirun

A Python CLI that tells a CI pipeline which components of a monorepo changed — including components affected through shared dependencies — so the pipeline only builds, tests and deploys those.

Supports Azure Pipelines and GitHub Actions.

> **Status:** early development. See [docs/design.md](docs/design.md) for the design and roadmap.

## Development

```bash
uv sync
uv run pre-commit install
uv run pytest
uv run shouldirun --version
```
