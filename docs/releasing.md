# Releasing

Releases are published to PyPI by [`.github/workflows/release.yml`](../.github/workflows/release.yml) when a `v*` tag is pushed. It uses [trusted publishing](https://docs.pypi.org/trusted-publishers/): GitHub proves its identity to PyPI with a short-lived OIDC token, so no API token is stored anywhere.

## One-time setup

1. **PyPI:** at <https://pypi.org/manage/account/publishing/>, add a *pending publisher* (the project doesn't exist on PyPI until the first upload):
   - PyPI project name: `shouldirun`
   - Owner: `c-hickling`
   - Repository: `shouldirun`
   - Workflow name: `release.yml`
   - Environment name: `pypi`
2. **GitHub:** in the repository's *Settings → Environments*, create an environment named `pypi`. Optionally add yourself as a required reviewer, so every publish waits for a click.

## Each release

1. Bump `version` in `pyproject.toml`, run `uv lock`, and move the changes in `CHANGELOG.md` under a new `## [X.Y.Z] - YYYY-MM-DD` heading. (`tests/test_readme.py` checks that the CHANGELOG has the current version.)
2. Merge to `main` through a PR, and wait for CI to pass.
3. Tag the merge commit and push the tag:

   ```bash
   git checkout main && git pull
   git tag vX.Y.Z
   git push origin vX.Y.Z
   ```

4. Watch the *Release* workflow. `build` checks that the tag matches the version, builds the wheel and sdist, and smoke-tests the wheel. `publish` then uploads them (after approval, if the environment has reviewers).
5. Check the published package from a clean environment:

   ```bash
   python -m venv /tmp/check && /tmp/check/bin/pip install shouldirun==X.Y.Z
   /tmp/check/bin/shouldirun --version
   ```

## If something fails

- **`build` fails** (for example, the tag doesn't match the version): nothing was uploaded. Fix the problem, delete the tag (`git push origin :refs/tags/vX.Y.Z && git tag -d vX.Y.Z`), and tag again.
- **`publish` fails before uploading** (for example, the trusted publisher isn't set up): fix the setup and *re-run the failed job* from the Actions page. There's no need to re-tag.
- **Something was uploaded but is broken:** PyPI never allows the same version to be uploaded twice, even after deleting it. Yank the broken release on PyPI and release `X.Y.Z+1`.
