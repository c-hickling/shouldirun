# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-07

The first release.

### Added

#### Config and validation

- `shouldirun.yaml` (version 1): components with `paths`, `ignore` and `depends_on`; `global_triggers`; `settings.default_branch` and `settings.on_unknown_base`.
- Gitignore-style patterns, anchored to the repository root.
- Strict validation: unknown keys, duplicate keys, bad component names, reserved names (`any`, `affected`, `components`), unknown dependencies, and dependency cycles shown in full.
- `shouldirun validate` warns about patterns and global triggers that match no tracked file, and components whose `ignore` removes everything; `--strict` turns the warnings into errors.

#### Detection engine

- Direct, dependency (transitive) and global-trigger reasons for each affected component, and a list of unowned files.
- `--all` to mark every component affected, and `--files` to check any list of paths without git.
- `shouldirun graph` prints the dependency graph.

#### Git and local runs

- Local runs compare `HEAD` with its merge base on `origin/<default_branch>` (or `<default_branch>` without a remote). `--base` compares with any ref.
- Renames count as a delete plus an add, so both the old and the new owner are affected.
- Clear errors for shallow clones, missing base commits and broken repositories.

#### CI integration

- GitHub Actions: the base comes from the `pull_request`, `pull_request_target`, `push` (including new branches) and `merge_group` events.
- Azure Pipelines: the base is the PR target branch, or the last successful build of the pipeline on the branch, looked up through the REST API.
- When the base can't be determined, every component is marked affected with a warning (`on_unknown_base: all`), or the command fails (`on_unknown_base: error`).

#### Output formats

- `table` (default), `json` (versioned schema), `azure` (output variables) and `github` (`$GITHUB_OUTPUT` and the job summary).
- Exit codes: `0` success, `1` config or usage error, `2` git or base error, `3` internal error.

[0.1.0]: https://github.com/c-hickling/shouldirun/releases/tag/v0.1.0
