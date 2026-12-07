# Phase 4: Release v0.1.0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Everything needed to publish `shouldirun` 0.1.0 to PyPI from a `v0.1.0` tag: clean package contents, a release workflow using trusted publishing, a complete README that renders on PyPI, and a CHANGELOG. The irreversible steps (creating the PyPI trusted publisher, pushing the tag) stay with the user, written up as a short release runbook.

**Architecture:**

- `release.yml` runs on `v*` tags. Its jobs:
  - **verify:** the tag matches `pyproject.toml`'s version.
  - **build:** the wheel and sdist, uploaded as an artifact.
  - **publish:** downloads the artifact and runs `pypa/gh-action-pypi-publish` with OIDC (`id-token: write`, environment `pypi`). No API token is stored anywhere.
- The CI `package` job also checks what goes into the sdist.
- README examples are tested: every YAML config block in the README must validate.

**Tech Stack:** As before, plus `pypa/gh-action-pypi-publish@release/v1` (the ref its maintainers recommend), `actions/upload-artifact@v7` and `actions/download-artifact@v8` (the current major versions, checked with `git ls-remote`).

**Spec:** [docs/design.md](../../design.md): §12 Phase 4, and §11 (prior art).

## Global Constraints

- The version becomes `0.1.0`. The tag is `v0.1.0`. Tag and version must match, or the release fails before building.
- Claude does not push tags, publish to PyPI, or configure pypi.org or GitHub settings. Those steps go in `docs/releasing.md` for the user.
- The sdist contains only `src/`, `tests/`, `examples/`, `README.md`, `LICENSE`, `CHANGELOG.md` and `pyproject.toml`. Tests need `examples/`. It never contains `.superpowers/`, `docs/`, `.github/` or the root `shouldirun.yaml`.
- The README is the PyPI long description, so every link in it is an absolute `https://github.com/c-hickling/shouldirun/...` URL. Relative links break on pypi.org.
- Comparison claims are limited to what was checked:
  - `dorny/paths-filter`: GitHub-only path filters, no dependency graph.
  - `JensDll/should-run`: a reusable GitHub workflow where projects are directories, with no dependency graph.
  - Nx, Turborepo, Pants and Bazel: build systems with affected-detection built in.
- Branch `phase-4-release` (created with `--no-track`). Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **A tag that doesn't match the version:** `v0.1.1` on a `0.1.0` tree must fail the release before anything is built or published (Task 2).
2. **Package contents:** a local build on a dev machine must not ship the git-ignored `.superpowers/` scratch files, `docs/` or `.github/`. The sdist must still be able to run its own tests (Task 1).
3. **README on PyPI:** relative links, and code blocks that look fine on GitHub but are wrong (Task 3).
4. **README examples drifting from the code:** a config example that no longer validates, or a CLI flag that no longer exists (Task 3 tests).
5. **The version test breaking on every bump:** `test_version_matches_package_metadata` hard-codes `0.1.0.dev0` (a deferred minor from Phase 0). It must not need editing at release time (Task 1).

---

### Task 1: Package metadata and contents

**Files:**

- Modify: `pyproject.toml`, `tests/test_cli.py`
- Create: `tests/test_packaging.py`

**Interfaces:**

- Produces: version `0.1.0`, which `importlib.metadata` reports.

- [ ] **Step 1: Write the failing tests**
  - `test_cli.py::test_version_matches_package_metadata` becomes `__version__ == importlib.metadata.version("shouldirun")`. Add `test_version_is_release` (`not re.search(r"dev|rc|a|b", __version__)`), which fails on `0.1.0.dev0`.
  - `tests/test_packaging.py::test_sdist_contents(tmp_path)`:
    - Run `uv build --sdist --out-dir tmp_path` with `cwd` set to the project root (found from `__file__`). Skip if `uv` isn't on `PATH`.
    - Read the sdist's member names with `tarfile`.
    - Assert that `src/shouldirun/cli.py`, `tests/test_cli.py`, `examples/monorepo/shouldirun.yaml`, `CHANGELOG.md` and `LICENSE` are all present.
    - Assert that no member contains `.superpowers/`, `docs/` or `.github/`, and that the root `shouldirun.yaml` isn't present.
- [ ] **Step 2: Run them to see them fail.** `test_version_is_release` fails, and `test_sdist_contents` fails on `docs/` being present and `CHANGELOG.md` missing.
- [ ] **Step 3: Implement**
  - `version = "0.1.0"`, then run `uv lock`.
  - `build-system.requires = ["hatchling>=1.27"]` (PEP 639 `license-files`).
  - `[tool.hatch.build.targets.sdist] only-include = [...]`, using the list from Global Constraints.
  - Add `keywords`, the classifiers `Development Status :: 4 - Beta`, `Environment :: Console`, `Intended Audience :: Developers`, `Topic :: Software Development :: Build Tools` and `Operating System :: OS Independent`.
  - Add `[project.urls]` entries `Homepage`, `Issues` and `Changelog` (absolute GitHub URLs).
  - Create a placeholder `CHANGELOG.md`. Its content comes in Task 3.
- [ ] **Step 4: Run** `uv run pytest -q`. Expected: all pass.
- [ ] **Step 5: Commit** `build: version 0.1.0, release metadata and sdist contents`.

---

### Task 2: Release workflow and runbook

**Files:**

- Create: `.github/workflows/release.yml`, `docs/releasing.md`
- Modify: `.github/workflows/ci.yml` (the `package` job also builds the sdist and installs it)

- [ ] **Step 1: Write `release.yml`**
  - `on: push: tags: ["v*"]`, with top-level `permissions: contents: read`.
  - Job `build`:
    - checkout, then setup-uv (Python 3.14)
    - the step `Check tag matches version`: `test "${GITHUB_REF_NAME#v}" = "$(uv version --short)"`, with a clear `::error::` message on mismatch
    - `uv build`
    - a smoke install of the wheel in a fresh venv running `shouldirun --version`
    - `actions/upload-artifact@v7`, name `dist`
  - Job `publish`:
    - `needs: build`, `environment: pypi` (with a `url` pointing at the PyPI project), and `permissions: id-token: write`
    - `actions/download-artifact@v8` into `dist/`
    - `pypa/gh-action-pypi-publish@release/v1`
- [ ] **Step 2: Add to the CI `package` job:** `uv build` (both artifacts) and an sdist install check: `uv pip install --python /tmp/sdist-venv dist/*.tar.gz && /tmp/sdist-venv/bin/shouldirun --version`.
- [ ] **Step 3: `docs/releasing.md`.** It covers:
  - one-time setup: the pypi.org pending trusted publisher (owner `c-hickling`, repo `shouldirun`, workflow `release.yml`, environment `pypi`), and the GitHub environment `pypi`, optionally with required reviewers
  - per release: bump the version, update the CHANGELOG, merge, `git tag vX.Y.Z && git push origin vX.Y.Z`, watch the workflow, and check `pip install shouldirun==X.Y.Z` in a clean venv
  - what to do if publishing fails (fix, then delete and re-push the tag *only if nothing was uploaded*, because PyPI never allows re-uploading a version)
- [ ] **Step 4: Verify**
  - `uvx --from actionlint-py actionlint .github/workflows/*.yml`. Expected: clean.
  - Simulate the tag check locally: `GITHUB_REF_NAME=v0.1.0` passes and `GITHUB_REF_NAME=v0.1.1` fails, using the step's exact shell.
- [ ] **Step 5: Commit** `ci: release workflow with PyPI trusted publishing; release runbook`.

---

### Task 3: README, CHANGELOG and tested examples

**Files:**

- Modify: `README.md`, `CHANGELOG.md`
- Create: `tests/test_readme.py`

**README outline:**

1. **Title and one-line pitch,** with badges for CI and PyPI (absolute URLs).
2. **Why:** the problem in 3 or 4 sentences: no job-level path filters in Azure, and hand-rolled `git diff` scripts that get the base wrong and ignore shared code.
3. **Quick start:**
   - `pip install shouldirun`
   - a minimal `shouldirun.yaml`, a YAML block with `version: 1`
   - `shouldirun validate`
   - `shouldirun changed`, with sample table output
   - `shouldirun graph`
4. **CI integration:** the existing GitHub and Azure snippets, plus the token note and the fallback note.
5. **Config reference:**
   - a table of every field (§4.2)
   - pattern rules (root-anchored, `**/` for any depth, `ignore`, no `!`)
   - validation (§4.4)
   - reserved names
6. **CLI reference:**
   - the commands and flags (`changed`, `validate`, `graph`)
   - how the base is chosen (§6.1, short)
   - output formats (the JSON shape, as a `json` block)
   - exit codes
7. **Troubleshooting:**
   - a shallow clone
   - Azure token not mapped
   - "could not determine the base commit" and fallback
   - `pull_request_target`
   - only committed changes are compared (uncommitted ones are ignored)
   - not a git repository / dubious ownership
   - git 2.28 or newer is needed
8. **Comparison:** the claims in Global Constraints only.
9. **Development and License.**

- [ ] **Step 1: Write the failing tests** in `tests/test_readme.py`. It reads `README.md` from the project root.
  - `test_yaml_config_examples_validate`: every fenced `yaml` block whose first non-comment line is `version: 1` passes `parse_config(yaml.safe_load(block), source="README")`. Assert at least one such block exists.
  - `test_cli_flags_in_readme_exist`: every `--flag` appearing in a `shouldirun …` command line in the README is listed in that command's `--help` output (via `CliRunner`).
  - `test_readme_links_are_absolute`: no Markdown link target starts with anything other than `http`, `#` or `mailto:`.
  - `test_changelog_has_current_version`: `CHANGELOG.md` contains `## [<__version__>]`.
- [ ] **Step 2: Run them to see them fail.** The current README has relative links, and the CHANGELOG is a placeholder.
- [ ] **Step 3: Write the README and CHANGELOG**
  - The CHANGELOG uses Keep a Changelog: `## [0.1.0] - 2026-12-07`, with Added items grouped by area: config and validation, detection engine, git and local runs, CI integration, output formats.
  - Fix the README's relative links in the same pass.
- [ ] **Step 4: Run** `uv run pytest -q`, then render-check: `uvx twine check dist/*` after `uv build`. Expected: `PASSED` for both files.
- [ ] **Step 5: Commit** `docs: README for 0.1.0 with tested examples; CHANGELOG`.

---

### Task 4: Release dry run ("done when", as far as is possible without publishing)

- [ ] **Step 1: Clean install.** In a scratch directory, build into it with `uv build --out-dir <scratch>/dist`. Create a fresh venv with **Python 3.11**, install the *wheel* and then, in another fresh venv, the *sdist*. Run `shouldirun --version` from each. Expected: `shouldirun 0.1.0`, twice.
- [ ] **Step 2: Follow the README quick start literally** in a scratch git repo, using the 3.11 venv's `shouldirun`:
  - `git init`
  - write the README's example config and a file per component
  - commit to `main`
  - branch, change a shared file and commit
  - run `shouldirun validate`, `shouldirun changed` and `shouldirun graph`, exactly as the README shows them

  Expected: the output matches the README's sample in substance (the same components affected, for the same reasons).
- [ ] **Step 3: Run the sdist's own tests.** Unpack the sdist and run `uv run --isolated pytest -q -p no:cacheprovider` inside it. Expected: all pass, which proves `only-include` kept everything the tests need.
- [ ] **Step 4:** Record the results in the ledger. Commit only if a dry-run step changed a file. Otherwise nothing is committed.
