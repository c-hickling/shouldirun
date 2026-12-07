import os

import pytest

CI_VARS = ("GITHUB_ACTIONS", "TF_BUILD", "BUILD_REASON")


def test_a_set_ci_env_in_one_test(monkeypatch: pytest.MonkeyPatch) -> None:
    for var in CI_VARS:
        monkeypatch.setenv(var, "true")
    assert all(var in os.environ for var in CI_VARS)


def test_b_ci_env_is_clean_in_the_next() -> None:
    assert not any(var in os.environ for var in CI_VARS)


def test_c_real_ci_variables_are_removed() -> None:
    prefixes = ("GITHUB_", "RUNNER_", "BUILD_", "SYSTEM_", "AGENT_")
    assert "TF_BUILD" not in os.environ
    assert not any(key.startswith(prefixes) for key in os.environ)
