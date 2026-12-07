"""Base selection inside Azure Pipelines (§6.3)."""

import json
from collections.abc import Mapping
from urllib.parse import quote, urlencode

from shouldirun.ci.http import HttpError, HttpGet
from shouldirun.ci.local import shallow_suffix
from shouldirun.errors import GitError, UnknownBaseError
from shouldirun.git import Git
from shouldirun.model import BaseRef

AUTH_HINT = (
    "map the pipeline token into the step that runs shouldirun:\n"
    "  env:\n"
    "    SYSTEM_ACCESSTOKEN: $(System.AccessToken)"
)

_LOOKUP_VARS = ("SYSTEM_COLLECTIONURI", "SYSTEM_TEAMPROJECT", "SYSTEM_DEFINITIONID")


def _branch_name(ref: str) -> str:
    return ref.removeprefix("refs/heads/")


def builds_url(env: Mapping[str, str]) -> str:
    """The Builds API query for the last successful build of this pipeline on this branch."""
    query = urlencode(
        {
            "definitions": env["SYSTEM_DEFINITIONID"],
            "branchName": env["BUILD_SOURCEBRANCH"],
            "statusFilter": "completed",
            "resultFilter": "succeeded",
            "$top": "1",
            "queryOrder": "finishTimeDescending",  # newest first; $top=1 is then the latest
            "api-version": "7.1",
        }
    )
    collection = env["SYSTEM_COLLECTIONURI"].rstrip("/")
    return f"{collection}/{quote(env['SYSTEM_TEAMPROJECT'])}/_apis/build/builds?{query}"


def _pull_request_base(git: Git, env: Mapping[str, str]) -> BaseRef:
    target = _branch_name(env.get("SYSTEM_PULLREQUEST_TARGETBRANCH", ""))
    candidate = f"origin/{target}"
    merge_base = git.merge_base(candidate, "HEAD") if git.resolve_commit(candidate) else None
    if merge_base is None:
        raise GitError(
            f"cannot find {candidate} to compare the pull request against{shallow_suffix(git)}"
        )
    return BaseRef(merge_base, f"azure: PR target {candidate}")


def _last_successful_build(git: Git, env: Mapping[str, str], http: HttpGet) -> BaseRef:
    if not env.get("SYSTEM_ACCESSTOKEN"):
        raise UnknownBaseError(
            "SYSTEM_ACCESSTOKEN is not set, so the last successful build can't be looked up; "
            + AUTH_HINT
        )
    for var in (*_LOOKUP_VARS, "BUILD_SOURCEBRANCH"):
        if not env.get(var):
            raise UnknownBaseError(
                f"{var} is not set, so the last successful build can't be looked up"
            )

    headers = {"Authorization": f"Bearer {env['SYSTEM_ACCESSTOKEN']}", "Accept": "application/json"}
    try:
        body = http(builds_url(env), headers)
    except HttpError as exc:
        hint = "; check the pipeline's job authorization scope" if exc.status in (401, 403) else ""
        raise UnknownBaseError(
            f"Azure DevOps API request failed ({exc.status}): {exc}{hint}"
        ) from None

    branch = _branch_name(env["BUILD_SOURCEBRANCH"])
    try:
        builds = json.loads(body)["value"]
        if not builds:
            raise UnknownBaseError(f"no successful build of this pipeline on {branch} yet")
        sha, number = builds[0]["sourceVersion"], builds[0]["buildNumber"]
    except (ValueError, KeyError, TypeError, IndexError):
        raise UnknownBaseError("unexpected response from the Azure DevOps builds API") from None

    resolved = git.resolve_commit(sha)
    if resolved is None:
        message = f"commit {sha[:7]} of the last successful build is not in this clone"
        if git.is_shallow():
            raise GitError(message + shallow_suffix(git))
        raise UnknownBaseError(message + " (force push?)")
    return BaseRef(resolved, f"azure: last successful build {number}")


def resolve_azure_base(git: Git, env: Mapping[str, str], http: HttpGet) -> BaseRef:
    if env.get("BUILD_REASON") == "PullRequest":
        return _pull_request_base(git, env)
    return _last_successful_build(git, env, http)
