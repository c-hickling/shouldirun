# Phase 0: Foundations Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** An installable, empty-but-real `shouldirun` package with a working `--version`, strict quality tooling, and a green GitHub Actions CI on Python 3.11–3.13.

**Architecture:** uv-managed project with a `src/` layout and a hatchling build backend. A Typer app in `cli.py` with a root callback that handles `--version`. This is the skeleton Phase 1 adds `changed`, `validate` and `graph` to. Quality gates (Ruff, mypy strict, pytest with coverage) run identically through pre-commit locally and in CI, using the versions in `uv.lock`.

**Tech Stack:** Python ≥3.11, uv, hatchling, Typer, pytest, pytest-cov, Ruff, mypy, pre-commit, GitHub Actions (`astral-sh/setup-uv`).

**Spec:** [docs/design.md](../../design.md), §9 (architecture, dependencies) and §12 Phase 0.

## Global Constraints

- Supported Python: 3.11, 3.12 and 3.13 (`requires-python = ">=3.11"`). The CI matrix tests exactly these three.
- Runtime dependencies in this phase: `typer` only. Pydantic, PyYAML and pathspec arrive in Phase 1, when code needs them.
- Package name `shouldirun`, import package `shouldirun`, console script `shouldirun = "shouldirun.cli:main"`.
- mypy runs with `strict = true`. Ruff is both linter and formatter.
- Coverage gate: 90% with branch coverage (`fail_under = 90`, `branch = true`), enforced by `pytest`, not by a separate step.
- Licence: MIT. Copyright line: `Copyright (c) 2026 <git config user.name>`.
- Work on branch `phase-0-foundations`. Every commit message ends with the line `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Do not push or open a PR without the user's go-ahead (Task 3, Step 6).

## Review Focus

1. **Installed from a wheel, not editable:** a broken `src/` packaging config still passes `uv run` (editable install) but breaks `pip install`. Task 3 builds the wheel in CI, installs it in a clean venv and runs `shouldirun --version`.
2. **Oldest supported Python (3.11):** syntax or stdlib features from 3.12+ (e.g. `type` aliases, `typing.override`) must not slip in. The CI matrix catches this. mypy `python_version = "3.11"` catches it locally too.
3. **`python -m shouldirun`:** people (and some CI images) call the module, not the script. Task 1 tests it via `__main__.py`.
4. **Bare `shouldirun` with no arguments:** this should print help and exit `0`, not show a traceback or a confusing "missing command" error. Task 1 tests it.
5. **Stale lockfile:** if `pyproject.toml` changes without `uv lock`, CI must fail rather than silently resolve new versions. Task 3 uses `uv sync --locked`.

---

### Task 1: Package skeleton with `--version`

**Files:**

- Create: `pyproject.toml`, `uv.lock` (generated), `src/shouldirun/__init__.py`, `src/shouldirun/__main__.py`, `src/shouldirun/cli.py`, `src/shouldirun/py.typed`, `tests/test_cli.py`, `LICENSE`

**Interfaces:**

- Produces: `shouldirun.__version__: str`, read from installed package metadata via `importlib.metadata.version("shouldirun")`; `shouldirun.cli.app: typer.Typer`; `shouldirun.cli.main() -> None`, which calls `app()`. Phase 1 registers commands on `app`.

- [ ] **Step 1: Create the branch and project**

```bash
git checkout -b phase-0-foundations
```

Write `pyproject.toml` with:

- `[project]`: name `shouldirun`, version `0.1.0.dev0`, description from the README's first sentence, `readme = "README.md"`, `license = "MIT"`, `requires-python = ">=3.11"`, `dependencies = ["typer>=0.12"]`, classifiers for Python 3.11/3.12/3.13 and `Typing :: Typed`.
- `[project.scripts] shouldirun = "shouldirun.cli:main"`.
- `[project.urls]` Repository = `https://github.com/c-hickling/shouldirun`.
- `[build-system]` hatchling. `[tool.hatch.build.targets.wheel] packages = ["src/shouldirun"]`.
- `[dependency-groups] dev = ["pytest", "pytest-cov", "ruff", "mypy", "pre-commit"]`, added via `uv add --dev …` so versions are locked.
- `[tool.pytest.ini_options]`: `testpaths = ["tests"]`, `addopts = "--cov=shouldirun --cov-report=term-missing --cov-fail-under=90"`.
- `[tool.coverage.run] branch = true, source = ["shouldirun"]`.

Write `LICENSE` with the standard MIT text and the copyright line from Global Constraints. Create an empty `src/shouldirun/py.typed`.

- [ ] **Step 2: Write the failing tests** in `tests/test_cli.py`

```python
import subprocess, sys
from typer.testing import CliRunner
from shouldirun import __version__
from shouldirun.cli import app

runner = CliRunner()

def test_version_flag_prints_name_and_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout == f"shouldirun {__version__}\n"

def test_version_matches_package_metadata():
    assert __version__ == "0.1.0.dev0"

def test_no_arguments_shows_help_and_exits_zero():
    result = runner.invoke(app, [])
    assert result.exit_code == 0
    assert "Usage" in result.stdout

def test_python_dash_m_runs_cli():
    proc = subprocess.run([sys.executable, "-m", "shouldirun", "--version"],
                          capture_output=True, text=True, check=False)
    assert proc.returncode == 0
    assert proc.stdout.strip() == f"shouldirun {__version__}"
```

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest -p no:cacheprovider --no-cov`
Expected: collection error, `ModuleNotFoundError: No module named 'shouldirun'` (or `ImportError` on `cli`).

- [ ] **Step 4: Implement**

- `src/shouldirun/__init__.py`: `__version__ = importlib.metadata.version("shouldirun")`, plus `__all__ = ["__version__"]`.
- `src/shouldirun/cli.py`: `app = typer.Typer(no_args_is_help=True, add_completion=False, help="Tell CI which monorepo components changed.")`. Add a root `@app.callback()` with an eager `--version` option (`is_eager=True`) whose callback echoes `shouldirun {__version__}` and raises `typer.Exit()`. Add `def main() -> None: app()`.
- `src/shouldirun/__main__.py`: `from shouldirun.cli import main` then `main()` under `if __name__ == "__main__":`.

Typer may print help with exit code `2` for `no_args_is_help` on a group, depending on version. If `test_no_arguments_shows_help_and_exits_zero` fails on the exit code, switch to `@app.callback(invoke_without_command=True)` and, when `ctx.invoked_subcommand is None`, echo `ctx.get_help()` and raise `typer.Exit(0)`.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest`
Expected: 4 passed, coverage ≥ 90%. Lines in `__main__.py` run in a subprocess won't be counted. If coverage falls below 90% because of this, add `src/shouldirun/__main__.py` to `[tool.coverage.run] omit` rather than lowering the gate.

Also run: `uv run shouldirun --version`
Expected: `shouldirun 0.1.0.dev0`

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock LICENSE src tests
git commit -m "feat: package skeleton with --version"
```

---

### Task 2: Lint, type-check and pre-commit

**Files:**

- Modify: `pyproject.toml` (tool config)
- Create: `.pre-commit-config.yaml`
- Modify: `README.md` (add a Development section)

**Interfaces:**

- Consumes: the package from Task 1.
- Produces: three commands Task 3's CI runs verbatim: `uv run ruff check .`, `uv run ruff format --check .`, `uv run mypy`.

- [ ] **Step 1: Configure the tools** in `pyproject.toml`

- `[tool.ruff]`: `target-version = "py311"`, `line-length = 100`, `src = ["src", "tests"]`.
- `[tool.ruff.lint] select = ["E", "F", "W", "I", "B", "UP", "SIM", "RUF", "PT", "N", "S"]`. Add `per-file-ignores` for `tests/**` = `["S101", "S603"]` (assert, subprocess).
- `[tool.mypy]`: `strict = true`, `python_version = "3.11"`, `files = ["src", "tests"]`.

- [ ] **Step 2: Run the checks and fix what they report**

Run: `uv run ruff check . && uv run ruff format --check . && uv run mypy`
Expected after fixes: `All checks passed!`, `N files already formatted`, `Success: no issues found`. Test functions need `-> None` annotations under strict mypy. Fix the code, don't loosen the config.

- [ ] **Step 3: Add `.pre-commit-config.yaml`**

- Repo `https://github.com/pre-commit/pre-commit-hooks` with hooks `trailing-whitespace`, `end-of-file-fixer`, `check-yaml`, `check-toml`, `check-merge-conflict`. Pin `rev` by running `uv run pre-commit autoupdate` after writing it.
- `repo: local` hooks that run the locked tool versions: `ruff-check` (`uv run ruff check --fix`), `ruff-format` (`uv run ruff format`), `mypy` (`uv run mypy`, `pass_filenames: false`). All use `language: system` and `types: [python]`.

- [ ] **Step 4: Verify pre-commit**

Run: `uv run pre-commit install && uv run pre-commit run --all-files`
Expected: every hook `Passed` (a first run may fix whitespace or EOFs; re-run until all pass).

- [ ] **Step 5: Add a Development section to `README.md`**

Add the commands `uv sync`, `uv run pre-commit install`, `uv run pytest` and `uv run shouldirun --version`, one line each, with no prose beyond a heading.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock .pre-commit-config.yaml README.md src tests
git commit -m "chore: add ruff, mypy strict and pre-commit"
```

---

### Task 3: GitHub Actions CI

**Files:**

- Create: `.github/workflows/ci.yml`

**Interfaces:**

- Consumes: the commands from Task 2 and `uv run pytest` from Task 1.

- [ ] **Step 1: Write `.github/workflows/ci.yml`**

- Triggers: `push` to `main`, `pull_request`. `concurrency: { group: ci-${{ github.ref }}, cancel-in-progress: true }`. `permissions: contents: read`.
- Every job: `actions/checkout@v4`, then `astral-sh/setup-uv@v6` with `enable-cache: true`, then `uv sync --locked`.
- Job `lint` (Python 3.13): ruff check, ruff format check, mypy.
- Job `test`: matrix `python-version: ["3.11", "3.12", "3.13"]`, `fail-fast: false`. Pass the version to setup-uv's `python-version` input, then `uv run pytest`.
- Job `package` (Python 3.13): `uv build`, then create a clean venv and install the built wheel: `uv venv /tmp/wheel-venv && uv pip install --python /tmp/wheel-venv dist/*.whl && /tmp/wheel-venv/bin/shouldirun --version`. This covers Review Focus #1.

- [ ] **Step 2: Lint the workflow locally**

Run: `uvx --from actionlint-py actionlint .github/workflows/ci.yml`
Expected: no output (exit 0).

- [ ] **Step 3: Check the 3.11 floor locally**

Run: `uv run --python 3.11 --isolated pytest`
Expected: 4 passed. This catches Review Focus #2 before CI does.

- [ ] **Step 4: Check the wheel locally** (same commands as the `package` job, with a scratch directory in place of `/tmp`)

Expected: `shouldirun 0.1.0.dev0`. Then delete `dist/` (it's already in `.gitignore`).

- [ ] **Step 5: Commit**

```bash
git add .github/workflows/ci.yml
git commit -m "ci: lint, type-check, test matrix and wheel smoke test"
```

- [ ] **Step 6: Push and confirm CI is green (ask the user first)**

Pushing publishes the repo's history. Confirm with the user, then:

```bash
git push -u origin phase-0-foundations
gh pr create --fill --base main
gh pr checks --watch
```

Expected: `lint`, `test (3.11)`, `test (3.12)`, `test (3.13)` and `package` all pass. This is the Phase 0 exit criterion from the spec, together with `uv run shouldirun --version` from Task 1.
