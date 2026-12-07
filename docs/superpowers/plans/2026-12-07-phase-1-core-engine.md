# Phase 1: Core Engine Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `shouldirun changed --files …` works end to end on a real config: load and validate YAML, map files to components, expand through dependencies, and print a table or JSON. `validate` and `graph` are added alongside it.

**Architecture:** There are three layers.

- **Config:** Pydantic models check types and shape. A second pass in plain Python checks meaning (names, references, cycles) and raises `ConfigError` with its own dotted paths.
- **Engine:** a pure `detect(config, files)` with no git, environment or filesystem access. It uses a `Matcher` that compiles root-anchored pathspec patterns.
- **CLI and outputs:** renderers take a `Detection` and a stream. The CLI converts every `ShouldirunError` to its exit code, and anything unexpected to exit code 3.

**Tech Stack:** Python ≥3.11, Typer + Rich, Pydantic v2, PyYAML, pathspec, pytest. Hypothesis is added as a dev dependency for one property test.

**Spec:** [docs/design.md](../../design.md): §3 concepts, §4 config, §5 algorithm, §7 CLI, §8 table and JSON output, §9 architecture, §12 Phase 1.

## Global Constraints

- Runtime dependencies after this phase: `typer>=0.16`, `pydantic>=2.7`, `pyyaml>=6.0.2`, `pathspec>=0.12`. The `test-lowest` CI job must pass. If a lower bound fails there, raise it and record a ruling.
- Dev dependencies added: `types-PyYAML`, `hypothesis`. Enable the mypy plugin `pydantic.mypy`.
- Component names match `^[a-z][a-z0-9_]*$`. The names `any` and `affected` are reserved.
- Patterns are anchored to the root. A pattern not starting with `/` or `**/` gets `/` prefixed (§4.3).
- Exit codes: `0` success, `1` config or usage error, `3` unexpected internal error. Code `2` (git) arrives in Phase 2.
- Machine output goes to stdout. Errors and warnings go to stderr.
- Output is ordered as components appear in the config file, never alphabetically and never in set order.
- Coverage: the 90% gate still applies. `config.py`, `matching.py` and `engine.py` each reach at least 95%.
- Branch `phase-1-core-engine` (cut from `phase-0-foundations`). Commits end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Anchoring surprises:** `uv.lock` must not match `sub/uv.lock`. `**/uv.lock` must match both. A bare directory pattern `services/api` must match files under it. Tested in Task 2.
2. **Messy file lists:** `./services/api/a.py`, `services\api\a.py`, duplicates and blank entries must normalize to one `services/api/a.py`. Tested in Task 2.
3. **Diamond and transitive dependencies:** each component is affected once, the `via` value is deterministic, and the result is identical across runs. Tested in Task 2, plus a Hypothesis property.
4. **Broken config files:** a missing file, an empty file, invalid YAML, or a list or scalar at the top level each give a one-line `ConfigError` with exit code 1 and no traceback. Tested in Tasks 1 and 4.
5. **Negated patterns (`!foo`):** gitignore treats a leading `!` as "un-ignore", which silently inverts matching here. Reject it in `paths`, `ignore` and `global_triggers`, and point the user to `ignore:`. Tested in Task 1.

---

### Task 1: Config loading and validation

**Files:**

- Create: `src/shouldirun/errors.py`, `src/shouldirun/config.py`, `tests/test_config.py`
- Modify: `pyproject.toml`, `uv.lock` (dependencies, mypy plugin)

**Interfaces:**

- Produces:
  - `errors.ShouldirunError(Exception)` with class attribute `exit_code: int = 1`; `errors.ConfigError(ShouldirunError)` with `exit_code = 1`.
  - `config.Settings(default_branch: str = "main", on_unknown_base: Literal["all", "error"] = "all")`.
  - `config.Component(paths: list[str], ignore: list[str] = [], depends_on: list[str] = [])`.
  - `config.Config(version: Literal[1], settings: Settings = Settings(), global_triggers: list[str] = [], components: dict[str, Component])`.
  - All models use `ConfigDict(extra="forbid", frozen=True)`. Pattern strings use `min_length=1`. `paths` has `min_length=1`, and so does `components`.
  - `config.parse_config(data: object, source: str) -> Config`.
  - `config.load_config(path: Path) -> Config`.
  - `config.find_cycle(graph: Mapping[str, Sequence[str]]) -> list[str] | None`.
  - Patterns are stored exactly as the user wrote them. Anchoring happens in `matching.py` (Task 2).

- [ ] **Step 1: Add dependencies**

```bash
uv add "pydantic>=2.7" "pyyaml>=6.0.2" "pathspec>=0.12"
uv add --dev types-PyYAML hypothesis
```

Add `plugins = ["pydantic.mypy"]` to `[tool.mypy]`.

- [ ] **Step 2: Write the failing tests** in `tests/test_config.py`

Use a helper `def cfg(**components: dict[str, object]) -> dict[str, object]` that returns `{"version": 1, "components": components}`. Assert with `pytest.raises(ConfigError, match=...)`. Every message starts with `"<source>: "`, and the tests pass `source="t.yaml"`.

| Test | Input | Expect |
| --- | --- | --- |
| `test_minimal_config_gets_defaults` | `cfg(api={"paths": ["a/**"]})` | `settings.default_branch == "main"`, `settings.on_unknown_base == "all"`, `global_triggers == []`, `components["api"].ignore == []` and `.depends_on == []` |
| `test_component_order_is_preserved` | components `web, api, shared` | `list(c.components) == ["web", "api", "shared"]` |
| `test_unknown_key_is_rejected` | `api={"paths": ["a"], "depend_on": []}` | match `r"t\.yaml: components\.api\.depend_on: Extra inputs are not permitted"` |
| `test_wrong_version_is_rejected` | `version: 2` | match `r"version"` |
| `test_component_needs_paths` | `api={"paths": []}` | match `r"components\.api\.paths"` |
| `test_no_components_is_rejected` | `{"version": 1, "components": {}}` | match `r"components"` |
| `test_invalid_name_is_rejected` | component `Api` | match `r"components\.Api: invalid component name 'Api'"` |
| `test_reserved_name_is_rejected` (parametrize `any`, `affected`) | component `any` | match `r"components\.any: 'any' is reserved"` |
| `test_unknown_dependency_is_rejected` | `api` depends on `shraed` | match `r"components\.api\.depends_on: unknown component 'shraed'"` |
| `test_self_dependency_is_rejected` | `api` depends on `api` | match `r"components\.api\.depends_on: component cannot depend on itself"` |
| `test_cycle_is_reported_in_full` | `api→shared`, `shared→worker`, `worker→api` | match `r"dependency cycle: api -> shared -> worker -> api"` |
| `test_negated_pattern_is_rejected` (parametrize: `paths`, `ignore`, `global_triggers`) | pattern `!docs/**` | match `r"negated pattern '!docs/\*\*' is not supported; use ignore instead"` |
| `test_find_cycle_none_for_dag` | `{"a": ["b"], "b": [], "c": ["a", "b"]}` | `is None` |
| `test_load_config_reads_yaml(tmp_path)` | file with the §4.2 example | `"worker" in c.components` |
| `test_load_config_missing_file(tmp_path)` | non-existent path | match `r"config file not found"` |
| `test_load_config_invalid_yaml(tmp_path)` | `"components: [unclosed"` | match `r"invalid YAML"` |
| `test_load_config_empty_or_non_mapping(tmp_path)` (parametrize `""`, `"- a\n"`, `"42\n"`) | — | match `r"expected a mapping at the top level"` |

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_config.py --no-cov -q`
Expected: collection error, `ModuleNotFoundError: No module named 'shouldirun.config'`.

- [ ] **Step 4: Implement `errors.py` and `config.py`**

`parse_config` runs in two passes:

1. `Config.model_validate(data)`. Convert any `ValidationError` into one `ConfigError`, one line per error, formatted `f"{source}: {'.'.join(map(str, err['loc']))}: {err['msg']}"`.
2. Plain-Python meaning checks, in this order: names (regex, then reserved), negated patterns (any pattern whose first character is `!`), `depends_on` references, then `find_cycle`. Raise on the first failure, using the message formats in the test table.

Before validating, `parse_config` raises `expected a mapping at the top level` when `data` isn't a `dict`. `yaml.safe_load("")` returns `None`, and that hits the same check.

`find_cycle` is a depth-first search in mapping order with white, grey and black marks. When it meets a grey node, it returns the path from that node back to itself. Iterating in mapping order makes the reported cycle deterministic.

`load_config` reads the file as UTF-8 and calls `yaml.safe_load`. It maps `FileNotFoundError` to `config file not found: <path>` and `yaml.YAMLError` to `invalid YAML: <first line of the error>`, and uses `str(path)` as the source.

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_config.py -q --cov-report=term-missing`
Expected: all pass, and `config.py` is at least 95% covered.

- [ ] **Step 6: Commit**

```bash
git add pyproject.toml uv.lock src/shouldirun/errors.py src/shouldirun/config.py tests/test_config.py
git commit -m "feat: config models, loading and validation"
```

---

### Task 2: Matching and the detection engine

**Files:**

- Create: `src/shouldirun/model.py`, `src/shouldirun/matching.py`, `src/shouldirun/engine.py`, `tests/test_matching.py`, `tests/test_engine.py`

**Interfaces:**

- Consumes: `Config` and `Component` from Task 1.
- Produces:
  - `model.DirectReason(files: tuple[str, ...])`, `model.DependencyReason(via: str)` and `model.GlobalReason(files: tuple[str, ...])`. These are frozen dataclasses, each with a `kind: ClassVar[str]` of `"direct"`, `"dependency"` or `"global"`.
  - `model.Reason = DirectReason | DependencyReason | GlobalReason`.
  - `model.ComponentResult(name: str, affected: bool, reasons: tuple[Reason, ...])`.
  - `model.Detection(components: tuple[ComponentResult, ...], changed_files: tuple[str, ...], unowned_files: tuple[str, ...])`, with property `affected -> tuple[str, ...]` (names in config order).
  - `matching.anchor(pattern: str) -> str` and `matching.normalize_path(path: str) -> str`.
  - `matching.Matcher(config: Config)` with methods `is_global_trigger(path: str) -> bool` and `owners(path: str) -> list[str]`. `owners` returns names in config order, after `ignore` is applied.
  - `engine.dependents(config: Config) -> dict[str, list[str]]`: the reverse graph, with every component as a key and the lists in config order.
  - `engine.detect(config: Config, changed_files: Iterable[str]) -> Detection`.

- [ ] **Step 1: Write the failing tests**

`tests/test_matching.py`:

- `test_anchor` (parametrized): `("uv.lock", "/uv.lock")`, `("/uv.lock", "/uv.lock")`, `("**/uv.lock", "**/uv.lock")`, `("services/api/**", "/services/api/**")`.
- `test_normalize_path` (parametrized): `"./services/api/a.py"`, `"services\\api\\a.py"` and `"/services/api/a.py"` all become `"services/api/a.py"`.
- `test_root_pattern_does_not_match_nested`: a config with global trigger `uv.lock`. Assert `is_global_trigger("uv.lock")` is true and `is_global_trigger("sub/uv.lock")` is false.
- `test_double_star_prefix_matches_any_depth`: with global trigger `**/uv.lock`, both paths are true.
- `test_bare_directory_pattern_matches_contents`: component paths `["services/api"]`. `owners("services/api/x/y.py") == ["api"]`.
- `test_ignore_removes_file_for_that_component_only`: `web` (paths `apps/web/**`, ignore `apps/web/**/*.md`) and `docs` (paths `**/*.md`). `owners("apps/web/README.md") == ["docs"]` and `owners("apps/web/main.ts") == ["web"]`.
- `test_file_with_several_owners`: two components both own `libs/**`. `owners` returns both, in config order.

`tests/test_engine.py`. The fixture config is §4.2 of the design: `shared`; `api` and `worker` depending on `shared`; `web` with an ignore rule; global triggers `azure-pipelines.yml` and `uv.lock`. Add `gateway` depending on `api` to make the chain transitive.

| Test | Files | Assert |
| --- | --- | --- |
| `test_direct_change_affects_owner_only` | `["apps/web/main.ts"]` | `affected == ("web",)`. web's reasons are `(DirectReason(("apps/web/main.ts",)),)` |
| `test_shared_change_expands_transitively` | `["libs/shared/u.py"]` | `affected == ("shared", "api", "worker", "gateway")`. api reasons `(DependencyReason("shared"),)`, gateway reasons `(DependencyReason("api"),)` |
| `test_directly_affected_gets_no_dependency_reason` | `["libs/shared/u.py", "services/api/a.py"]` | api reasons `== (DirectReason(("services/api/a.py",)),)` |
| `test_diamond_dependency_affected_once` | a separate config: `base`; `left` and `right` depend on `base`; `top` depends on both. Files `["base/x"]` | top reasons `== (DependencyReason("left"),)`, and it's affected once |
| `test_global_trigger_affects_everything` | `["uv.lock", "apps/web/main.ts"]` | every component is affected. web reasons `== (DirectReason(("apps/web/main.ts",)), GlobalReason(("uv.lock",)))`. shared reasons `== (GlobalReason(("uv.lock",)),)` |
| `test_ignored_only_change_affects_nothing` | `["apps/web/docs/a.md"]` | `affected == ()`, `unowned_files == ("apps/web/docs/a.md",)` |
| `test_unowned_files_reported` | `["README.md", "libs/shared/u.py"]` | `unowned_files == ("README.md",)` |
| `test_files_are_normalized_and_deduplicated` | `["./libs/shared/u.py", "libs\\shared\\u.py", ""]` | `changed_files == ("libs/shared/u.py",)` |
| `test_no_files_nothing_affected` | `[]` | `affected == ()`, and every component's `affected` is false |
| `test_dependents_reverse_graph` | — | `dependents(cfg) == {"shared": ["api", "worker"], "api": ["gateway"], "worker": [], "web": [], "gateway": []}` |
| `test_expansion_is_closed_and_deterministic` (Hypothesis) | `st.lists(st.sampled_from([...paths from the fixture and some unowned paths...]))` | (a) for every affected `c`, every `d` in `dependents(cfg)[c]` is affected; (b) `detect(cfg, files) == detect(cfg, list(reversed(files)))` for `affected`, as sets |

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_matching.py tests/test_engine.py --no-cov -q`
Expected: `ModuleNotFoundError` for `shouldirun.matching` and `shouldirun.engine`.

- [ ] **Step 3: Implement `model.py`, `matching.py` and `engine.py`**

- `normalize_path`: replace `\` with `/`, then strip leading `./` and `/` repeatedly.
- `Matcher` compiles one `pathspec.PathSpec` per component's `paths`, one per `ignore`, and one for `global_triggers`. All patterns go through `anchor`. Use the `"gitwildmatch"` pattern factory. If the installed pathspec version flags it as deprecated, use the replacement it names and record a ruling.
- `detect`:
  1. Normalize the files, drop empties and de-duplicate, keeping first-seen order.
  2. Collect the global-trigger files.
  3. Collect each component's direct files.
  4. Run a breadth-first search over `dependents`, seeded with the directly affected components in config order. Each component reached that isn't directly affected and hasn't been reached before gets `DependencyReason(via=<the component it was dequeued from>)`.
  5. When there are global files, every component also gets a `GlobalReason`.
  6. Reasons are ordered direct, then dependency, then global.
  7. A file is unowned when it has no owners and isn't a global trigger.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_matching.py tests/test_engine.py -q --cov-report=term-missing`
Expected: all pass. `matching.py` and `engine.py` are each at least 95% covered.

- [ ] **Step 5: Commit**

```bash
git add src/shouldirun/model.py src/shouldirun/matching.py src/shouldirun/engine.py tests/test_matching.py tests/test_engine.py
git commit -m "feat: path matching and dependency-aware detection engine"
```

---

### Task 3: Table, JSON and graph output

**Files:**

- Create: `src/shouldirun/outputs/__init__.py` (empty), `src/shouldirun/outputs/json.py`, `src/shouldirun/outputs/table.py`, `src/shouldirun/outputs/graph.py`, `tests/test_outputs.py`

**Interfaces:**

- Consumes: `Detection`, the `Reason` types, and `Config`.
- Produces:
  - `outputs.json.to_dict(detection: Detection) -> dict[str, Any]` and `outputs.json.render_json(detection: Detection, out: TextIO) -> None`. The latter writes `json.dumps(to_dict(d), indent=2) + "\n"`.
  - `outputs.table.describe_reason(reason: Reason) -> str` and `outputs.table.render_table(detection: Detection, console: rich.console.Console) -> None`.
  - `outputs.graph.render_graph_text(config: Config) -> str`.

- [ ] **Step 1: Write the failing tests** in `tests/test_outputs.py`

Build one `Detection` by hand: `shared` (direct on `libs/shared/u.py`), `api` (dependency via `shared`) and `web` (not affected). Set `unowned_files=("README.md",)`.

- `test_json_shape`: `to_dict(d) == {"schema_version": 1, "base": None, "head": None, "changed_files": ["libs/shared/u.py", "README.md"], "unowned_files": ["README.md"], "affected": ["shared", "api"], "components": {"shared": {"affected": True, "reasons": [{"kind": "direct", "files": ["libs/shared/u.py"]}]}, "api": {"affected": True, "reasons": [{"kind": "dependency", "via": "shared"}]}, "web": {"affected": False, "reasons": []}}}`. `base` and `head` stay `None` until Phase 2.
- `test_render_json_is_valid_json_with_trailing_newline`: `json.loads(buf.getvalue()) == to_dict(d)` and `buf.getvalue().endswith("\n")`.
- `test_global_reason_json`: `{"kind": "global", "files": ["uv.lock"]}`.
- `test_describe_reason` (parametrized):
  - `DirectReason(("a",))` → `"changed: a"`
  - `DirectReason(("a", "b", "c"))` → `"changed: a (+2 more)"`
  - `DependencyReason("shared")` → `"depends on shared"`
  - `GlobalReason(("uv.lock",))` → `"global trigger: uv.lock"`
- `test_render_table_lists_components_and_summary`: render to `Console(file=io.StringIO(), width=120, color_system=None)`. The output contains `"shared"`, `"api"`, `"web"`, `"depends on shared"`, `"2 changed files, 2 of 3 components affected"` and `"Unowned files (affect nothing): README.md"`.
- `test_render_graph_text`: for the engine fixture config (shared, api→shared, worker→shared, web, gateway→api) the output is `"shared\napi -> shared\nworker -> shared\nweb\ngateway -> api\n"`. A component with several dependencies is written `a -> b, c`.

- [ ] **Step 2: Run the tests to verify they fail**

Run: `uv run pytest tests/test_outputs.py --no-cov -q`
Expected: `ModuleNotFoundError: No module named 'shouldirun.outputs'`.

- [ ] **Step 3: Implement the three renderers**

The table has columns Component, Affected and Reason. Affected shows `✓` or `–`, and several reasons are joined with `"; "`. Below the table, print the summary line. Print the unowned line only when there are unowned files.

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_outputs.py -q`
Expected: all pass.

- [ ] **Step 5: Commit**

```bash
git add src/shouldirun/outputs tests/test_outputs.py
git commit -m "feat: table, json and graph renderers"
```

---

### Task 4: CLI commands, error handling and example config

**Files:**

- Modify: `src/shouldirun/cli.py`, `tests/test_cli.py`, `docs/design.md` (§7, the `--files` syntax)
- Create: `examples/monorepo/shouldirun.yaml`

**Interfaces:**

- Consumes: `load_config`, `detect`, the three renderers, and `ShouldirunError`.
- Produces: the commands `changed`, `validate` and `graph`. Phase 2 adds git-based detection to `changed` for when `--files` isn't given.

- [ ] **Step 1: Add the example config and update the design**

`examples/monorepo/shouldirun.yaml` is exactly the §4.2 example from the design. In design §7, change `--files F ...` to `--files F (repeatable)`. Click options can't take a variable number of values, so the CLI uses `--files a --files b`. In design §5 step 2, change `global(file=…)` to `global(files=[…])`, to match `GlobalReason(files)` and the JSON shape of `direct`.

- [ ] **Step 2: Write the failing tests**, appended to `tests/test_cli.py`

`EXAMPLE = "examples/monorepo/shouldirun.yaml"`. Each test uses `CliRunner().invoke(app, [...])` and reads `result.stdout` and `result.stderr`.

| Test | Args | Expect |
| --- | --- | --- |
| `test_changed_table_shows_dependency_expansion` | `changed --config EXAMPLE --files libs/shared/x.py` | exit 0. stdout contains `shared`, `api`, `worker` and `depends on shared` |
| `test_changed_json` | `… --format json` | exit 0. `json.loads(stdout)["affected"] == ["shared", "api", "worker"]` |
| `test_changed_repeatable_files` | `--files apps/web/a.ts --files services/api/b.py` with json | `affected == ["api", "web"]` |
| `test_changed_without_files_is_usage_error` | `changed --config EXAMPLE` | exit 1. stderr contains `--files` |
| `test_missing_config_is_clean_error` | `changed --config nope.yaml --files a` | exit 1. stderr contains `config file not found`. `Traceback` is not in stdout or stderr |
| `test_invalid_config_exits_1(tmp_path)` | a config with a cycle | exit 1. stderr contains `dependency cycle` |
| `test_validate_ok` | `validate --config EXAMPLE` | exit 0. stdout contains `is valid (4 components)` |
| `test_validate_bad(tmp_path)` | an unknown dependency | exit 1 |
| `test_graph_text` | `graph --config EXAMPLE` | exit 0. stdout contains `api -> shared` |
| `test_unexpected_error_exits_3(monkeypatch)` | patch `shouldirun.cli.detect` to raise `RuntimeError("boom")` | exit 3. stderr contains `internal error: boom` |
| `test_default_config_path(tmp_path, monkeypatch)` | `chdir` into a dir containing `shouldirun.yaml`; `changed --files a/x` | exit 0 |

- [ ] **Step 3: Run the tests to verify they fail**

Run: `uv run pytest tests/test_cli.py --no-cov -q`
Expected: the new tests fail with `No such command 'changed'` (exit code 2). The 5 existing tests still pass.

- [ ] **Step 4: Implement the commands in `cli.py`**

- Pass `pretty_exceptions_enable=False` to `typer.Typer(...)`.
- Add a context manager `_errors()` that wraps each command body:
  - `ShouldirunError` → `typer.echo(f"error: {e}", err=True)`, then `raise typer.Exit(e.exit_code)`.
  - Any other `Exception` → `typer.echo(f"internal error: {e}", err=True)`, then `raise typer.Exit(3)`.
- `changed`:
  - `--config: Path = Path("shouldirun.yaml")`
  - `--files: list[str] | None` (repeatable)
  - `--format: OutputFormat = table`, where `OutputFormat(str, Enum)` has the values `table` and `json`
  - With no `--files`, raise `ShouldirunError("git-based detection is not available yet; pass --files")`.
  - Import `detect` into `cli`'s namespace so the test can patch it.
  - The table renders to `rich.console.Console(highlight=False)`.
- `validate --config` prints `"<path> is valid (<N> components)"`.
- `graph --config --format text`, where `GraphFormat(str, Enum)` has only `text` for now.

- [ ] **Step 5: Run the tests to verify they pass, plus every check**

Run: `uv run pytest -q && uv run ruff check . && uv run ruff format --check . && uv run mypy`
Expected: all tests pass, coverage is at least 90%, and ruff and mypy are clean.

Run: `uv run --isolated --python 3.11 --resolution lowest-direct pytest -q`
Expected: all pass. If a lower bound fails, raise it in `pyproject.toml`, run `uv lock`, and record a ruling.

Run: `uv run shouldirun changed --config examples/monorepo/shouldirun.yaml --files libs/shared/x.py`
Expected: a table showing shared (changed), and api and worker (depends on shared). This is the Phase 1 "done when" check.

- [ ] **Step 6: Commit**

```bash
git add src/shouldirun/cli.py tests/test_cli.py examples docs/design.md
git commit -m "feat: changed, validate and graph commands"
```
