# Changelog

All notable changes to `biosimulant` are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

## [0.0.49] - 2026-12-31

### Added

- Apps can ask people to pick one way to give their input. `inputs.choices` in
  `apps/<slug>/app.yaml` names the groups to pick from; the form shows only the
  picked group, and a run takes only its inputs. Apps without it are unchanged.

### Changed

- `compute.max_containers` in `apps/<slug>/app.yaml` can be up to 100, not 5: how
  many runs of the app can go at once.

## [0.0.48] - 2026-12-22

### Added

- `biosimulant labs run --run-dir` gives each run its own working directory.
  Create `outputs/` there or use `BSIM_OUTPUT_DIR` to write files. The CLI lists
  generated files in `output-manifest.json` with relative paths and checksums,
  including files saved before a run failed.

### Changed

- App file checks (`biosimulant labs app validate` and Studio) say what is wrong in
  plain words, and what to do about it. Fields and files reported are unchanged.

## [0.0.47] - 2026-12-20

### Changed

- Publishing is replaced by revisions. `biosimulant labs push [lab] <ns/name>`
  saves a lab as a new revision (`POST /labs/{ns}/{name}/revisions`);
  `labs release *`, `labs publish` and `packages publish|ci` now exit with a
  message pointing at `labs push`. `labs versions` lists revisions
  (`--line`, `--cursor`).
- Lab references accept `ns/name@r<N>` and `ns/name@<hex revision id>`;
  legacy `ns/name@1.2.0` still parses and resolves.
- `biosimulant.lock` version 2 (`entries: [{lab, revision, sha256}]`); version
  1 lockfiles are still read. Lab children may use `lab`/`revision` in place
  of `package`/`version`.
- `lab.yaml` `package`/`version` are no longer required to build a `.bsilab`.
- `auth login` reports `canShareLabs` and names the `labs:share` scope
  (registry keys still carry it as `packages:write`); `canPublishPackages`
  remains as a deprecated alias.

### Added

- `biosimulant labs lock [lab]` resolves the lab's Hub children on the
  registry and writes a version 2 `biosimulant.lock`.
- `biosimulant labs push --manifest biosimulant-packages.yaml [--out] [--dry-run]`
  builds every lab in a package manifest and saves each as a revision, for CI.
  Entries with `publish: false` are built but skipped.

## [0.0.46] - 2026-12-19

### Added

- `SignalSpecError` (a `ValueError`) and `SignalSpecTypeError` (a `TypeError`)
  carry `module`, `direction`, `port`, `field`, `signal` and `reason`.

### Fixed

- Signal spec and port declaration errors now name the module, direction, port
  and offending field, e.g. `Module 'docking' input port 'receptor': array
  signal specs require a shape (field: shape)`. Errors raised while a module's
  `inputs()`/`outputs()` builds its specs name the module and direction, and
  signal value mismatches name the signal and, during a run, the output port.

- Runtime setup context keeps `environment.lock` files that are not beside a
  Lab manifest. Previously every file named `environment.lock` at any depth was
  dropped, so setup scripts that read their own lock files (for example
  `engines/<name>/environment.lock`) failed with missing inputs. The generated
  lock beside the root or an embedded child Lab's `lab.yaml`/`lab.yml` is still
  excluded. **Setup identity change:** Labs with such nested lock files get a new
  `context_sha256` and `setup_sha256`, so their prepared environments are
  rebuilt once; other Labs keep the same identity.

- Accept `dtype="string"` for array signals during output normalization and
  wire round trips, preserving Unicode text and the declared signal contract.

## [0.0.45] - 2026-12-08

### Added

- Headless server kits with checksum-pinned packages, explicit local-file input
  bindings and Linux/Slurm launchers.
- Non-executing preflight, reusable verified environments prepared before jobs,
  and caller-owned run directories preserving file outputs and local provenance.
- Resource admission bounded by process affinity, common cgroup limits and Slurm
  allocations instead of the physical server alone.

## [0.0.44] - 2026-11-28

### Added

- Optional Lab `runtime.setup.command` prepares software before dependencies and model imports, with bounded execution, immutable source identity and preparation provenance.

## [0.0.43] - 2026-11-20

### Added

- `biosimulant labs run --run-bundle` exports portable results and artifacts
  with file checksums and an exact workspace revision or Lab version.

## [0.0.42] - 2026-11-13

### Added

- Export standalone HTML reports for completed Lab runs using
  `biosimulant labs run --report-file <path>`.

### Changed

- Redesign the standalone `labs run --report-file` HTML report as a scientific
  run report. It identifies the run (package, version, outcome, simulated
  duration, modules, runtime), leads with key numeric results, and follows them
  with each module's tables and notes. Caveats and non-finite warnings sit next
  to the results they qualify, and technical details stay collapsed. Numeric
  table columns are right-aligned, and values keep their recorded precision up to six
  significant figures. The layout works in narrow Studio previews, on desktop
  and in print. The page stays self-contained, with inline CSS and no
  executable script, and keeps the `biosimulant-report-data` payload.

## [0.0.41] - 2026-10-27

### Added

- `labs run --unpack-root <directory>` exposes caller-owned package extraction
  through normal and managed-Python execution. Model-relative output files remain
  available after command return so a caller can retain them before cleanup.
  Existing commands keep temporary extraction when this option is omitted.

## [0.0.40] - 2026-10-25

### Added

- `graph` visuals can describe a tree: `layout: "tree"`, an optional `root`,
  branch `length` on edges with `length_unit`, and `support` on nodes. With
  `layout: "tree"` the payload must be one connected tree. Labs Serve draws
  trees as rectangular trees with every tip, support values and a scale bar,
  including large tree-shaped graphs that do not declare the layout.
- `heatmap` visuals accept `range: [min, max]` to fix the colour scale and
  `order: "given"` to keep the supplied row order.

### Changed

- Labs Serve groups similar rows and columns of square symmetric heatmaps,
  such as pairwise distances, says when the colour scale is fitted to the
  data, and no longer prints unitless units such as "1".

## [0.0.39] - 2026-10-24

### Fixed

- `labs run --json` no longer hides model output until the run ends. Model
  stdout and stderr lines are forwarded to stderr as they are printed, while
  stdout still carries only the JSON result.

### Added

- With `BIOSIM_PROGRESS_EVENTS=1`, lab runs write `BSIM_PROGRESS: {json}` lines
  to stderr at start, per whole percent of simulated time (or at least every
  5 seconds), and at finish, and show dependency install output as it happens.

## [0.0.38] - 2026-10-23

- Remove biological profile and payload grading. Legacy contracts/catalogue references remain descriptive; structural port, shape, dtype, format and unit checks remain.
- Add explicit `ExecutionOutcome` reporting for child-command failures and partial computations, retained in result documents and snapshots independently of outputs.
- Keep existing Lab interfaces and manifests readable. File-only work requires no visualization. The compatibility catalogue is optional runtime metadata.

## [0.0.37] - 2026-10-11

### Fixed

- Lab runs resolve all dependencies together in a disposable environment and
  execute in a fresh Python process, preventing installed/loaded version
  mismatches. Results record the actual environment. Live-object APIs validate
  dependencies instead of replacing packages in the caller's process.
- Run results are strict JSON. `labs run` (including `--results-file`,
  `--report-file` and `--json`) and `labs serve` replace NaN and ±Infinity
  with `null` and list each replacement under `non_finite_values`, so one
  diverging output no longer makes the whole results file unreadable by
  browsers, PostgreSQL or `jq`.

## [0.0.36] - 2026-09-20

- Labs are the only publishable and executable package resource. Standalone model packages and `.bsimodel` files are rejected; model components remain supported inside labs.

## [0.0.35] - 2026-09-18

### Added

- `biosimulant auth login --web` signs in through the browser. The console
  mints the key and hands it back over a loopback listener bound to a state
  this process generated, so no secret passes through a URL, a redirect or a
  shell history.
- `auth login` resolves a token to an account before storing it, and
  `auth status --verify` does the same for one already stored. A registry with
  no identity endpoint reports that the check was skipped and stores the token
  anyway, so other Registry API v1 services keep working.
- List the `compatibility` commands in `commands list`. They already ran, but
  the catalog the docs are generated from did not mention them.
- `commands list` entries carry `available`, and `unavailableReason` when it is
  false.

### Changed

- `biosimulant runs` reuses the credential `auth login` stored when
  `BIOSIMULANT_API_KEY` is unset, so one account does not need signing in to
  twice. Only a developer API key is reused, and only against the default API
  host.
- `runs start`, `runs upload`, `jobs list` and `jobs get` say what to use
  instead. None of them can succeed against the public API, and they are now
  listed as unavailable rather than published as working commands.
- The `labs serve` UI points at `runs create` and the MCP server rather than
  another application, and its "Add to lab" dialog gives the `add-model`,
  `vendor-model` and `pull` commands with the lab's own path filled in.

### Fixed

- Cancelling the sign-in prompt with Ctrl-C reports that it was cancelled
  instead of printing a traceback.
- `auth login` names the registry it is signing in to, says the token is a
  developer API key and where to create one, and says that local runs and
  public pulls need no sign-in at all.

## [0.0.34] - 2026-09-17

### Added

- Record per-connection compatibility evidence. `labs run` results now carry a
  `compatibility` section with provenance (standard, catalogue, runtime version
  and profile digests), a record for every wire with its mode (`verified`,
  `partial`, `structural` or `blocked`), issues and live value-check counts,
  value-check counts for every profiled port, and a capped list of violations.
- Report static wire modes from `labs validate` for source Labs, which now fails
  on wires whose declared profiles block.
- Add `CompatibilityRecorder`, `wire_mode`, `check_declared_contracts` and
  `CompatibilityError` (a `PackageError` with code `compatibility_blocked`).

### Changed

- A blocked wire, initial input or emitted value raises `CompatibilityError`
  carrying the partial record. `labs run`, `packages run` and `pack run` exit 2
  with a structured `compatibility_blocked` error, and `labs run` still writes
  `--results-file` as `{"status": "failed", "error": …, "compatibility": …}`.
  Managed Python child runs pass the same error back to the parent.
- Check profiled output values when a module emits them, not only when a wire
  carries them. An unchanged output file is checked once.
- Check each committed value once per wire instead of on every window it is read.

### Fixed

- Bind `model.yaml` port declarations, including contracts, for models that
  Labs load from directories, so profiles declared only in `model.yaml` are
  enforced in Lab runs. Lab initial inputs use those bound specs.
- Stop a model's `biosimulant==…` dependency pin from installing another
  runtime version into the interpreter that is running the Lab.

## [0.0.33] - 2026-09-17

### Added

- Accept an optional `biosim.execution_policy` in `model.yaml` that repeats the
  module's execution policy for tools that can't import model code. The Python
  attribute still decides when BioWorld invokes the module; loading a model whose
  declaration disagrees with the constructed module raises `PackageError`.
- Add `biosim.execution` with lab execution profiles (`finite`, `temporal`,
  `unknown`), static execution-phase wiring rules, and a source reader that
  resolves a model's policy without importing it.
- Report execution timing from `labs validate`, which now fails on declarations
  the source contradicts and on backward phase wiring between declared modules,
  and warns on unverifiable or missing declarations.
- Include the lab execution profile in `labs serve` `/api/lab` and resolved
  per-module policies in `labs run` results.

### Changed

- Hide duration, communication step and settle steps in the `labs serve` Run
  dialog for finite Labs, name the modules time settings apply to in mixed Labs,
  and send only runtime values the user changed.
- Cross runs in a single step when no module runs each window instead of
  iterating empty communication windows.
- Generate starter models that declare `execution_policy: each_window` in
  `model.yaml`.

### Fixed

- Apply Studio- and Desktop-shaped run input files: runtime overrides under
  `simulation_config.runtime`, initial inputs under `simulation_config`, and
  alias-keyed parameter overrides were previously ignored. Per-model parameter
  overrides now merge onto the Lab's parameters.

## [0.0.32] - 2026-09-17

### Changed

- Relay a managed runtime child process's output to stderr line by line while
  the lab runs, instead of only after it exits, so hosted runs show logs and
  progress for labs that need a different Python version.

## [0.0.31] - 2026-09-17

### Fixed

- Apply each model's `runtime.remote.init_kwargs` when `BIOSIM_REMOTE_EXECUTION=1`,
  expanding `${REMOTE_EXECUTION_MOUNT_ROOT}` from
  `BIOSIM_REMOTE_EXECUTION_MOUNT_ROOT`, so hosted runs use installed runtime
  dependencies and persistent caches as the hosted executor does.
- Put the interpreter's scripts directory on `PATH` before installing declared
  dependencies so models can invoke dependency console scripts such as `boltz`.

## [0.0.30] - 2026-09-17

### Changed

- Allow structurally valid connections when only one port declares a
  compatibility profile, reporting `PROFILE_PARTIAL` instead of blocking the
  wire. Live values are still checked against whichever profile is declared.
- Report a partial-profile warning once when a connection is created instead
  of repeating it at every communication boundary.

## [0.0.28] - 2026-09-13

### Added

- Add `biosimulant labs capabilities` and
  `labs run --require-local-capability` for conservative, hardware-aware
  local-first execution on declared CPU, memory, CUDA, or Apple MPS resources.

### Changed

- Generate canonical `execute(inputs, *, context)` starter models with an
  explicit `ExecutionPolicy.EACH_WINDOW` from both Lab creation commands.
- Route BioModule regression snapshots through `BioWorld` so canonical
  invocation policies, typed output normalization, and compatibility modules
  use the same execution path as Labs.
- Lead active documentation and first-party examples with the canonical
  execution contract while retaining one explicit temporal compatibility path.

### Removed

- Remove obsolete audit and V1-to-V1.5 migration documents that described
  superseded execution signatures.

## [0.0.27] - 2026-09-12

### Changed

- Preserve every module's typed terminal output signals in Lab run JSON and
  report results so managed and local runs retain inspectable scientific data.

## [0.0.26] - 2026-09-10

### Added

- Add `ExecutionPolicy`, immutable `ExecutionContext`, and the canonical
  `execute(inputs, *, context)` BioModule authoring contract for finite or
  temporal computation before, during, or after communication windows.
- Add deterministic dependency draining for once-before and once-after modules.

### Changed

- Route standalone model-package execution through BioWorld so invocation policy,
  signal timestamps, and output validation match Lab execution.
- Preserve existing temporal `advance_window()` behavior as the default while
  excluding canonical modules from zero-duration settle calls.
- Validate canonical signatures at registration, warn when `EACH_WINDOW` is only
  inherited, and commit normalized canonical output caches atomically with world
  signals.

## [0.0.22] - 2026-07-29

### Added

- Generate a standalone HTML report for `labs run --report-file`, completing
  headless report parity for Studio, Desktop, local terminals, and CI.

## [0.0.21] - 2026-07-29

### Added

- Add the canonical headless CLI contract, schema-v1 JSON/JSONL output,
  standardized exit codes, portable doctor/runtime commands, and top-level
  `validate` and `run` aliases.
- Add registry-qualified references, Registry API v1 discovery and publishing,
  registry-scoped credentials, and short-lived workspace token exchange.
- Add headless runs, remote-runs, jobs capability reporting, lab publishing,
  sync status, and release publishing workflows.

### Changed

- Make the MIT PyPI package the sole public CLI implementation used by local,
  Desktop, Studio, CI, and server environments.

### Removed

- Remove the proprietary extension contract and Desktop-binary CLI delegation.

## [0.0.20] - 2026-07-19

### Added

- Add explicit `biosimulant.hub.HubComposition` for resolving exact,
  lockfile-pinned public Hub Labs into a caller-owned `BioWorld`.
- Store composed Hub Lab payloads under the parent Lab's
  `.biosimulant/dependencies/` state instead of a shared machine cache.
- Add `biosimulant.lock` validation for package-backed child Labs and
  `--vendor-dependencies` for fully self-contained archival `.bsilab` releases.
- Add `--dependency-root` to `biosimulant labs run` for package-backed archives
  in read-only locations.

### Changed

- Keep ordinary Lab package payloads compact by preserving locked Hub package
  references; archive runtime state remains disposable and excluded from normal
  package output.

## [0.0.19] - 2026-07-19

### Added

- Add the open `Client` and `AsyncClient` interfaces for explicit managed,
  durable execution through the private Biosimulant developer API.
- Add typed run, result, artifact, error, timeout, and webhook verification
  contracts while leaving `BioWorld.run()` local and unchanged.

## [0.0.18] - 2026-06-05

### Added

- Add managed runtime support for local lab execution and serving.
- Add 3D Labs Serve visual support.
- Add GPU accelerator warning detection.

### Changed

- Improve lab command progress messages during package resolution, dependency
  installation, and runtime preparation.
- Add Python version validation and warnings for lab manifests.
- Improve PublicRegistryClient request headers and Cloudflare error handling.
- Disable uvicorn access logs for the Labs Serve API.

## [0.0.17] - 2026-06-03

### Changed

- Remove normal UI support for persistent manual input defaults while keeping
  runtime compatibility for existing `runtime.initial_inputs`.
- Consolidate lab wiring authoring into the World inspector and simplify model
  inspectors to read-only interface summaries.
- Keep run-modal input overrides ephemeral and prevent `Save & Run` from
  persisting input defaults.

## [0.0.16] - 2026-06-03

### Added

- Add root `biosimulant --version` output.
- Add Labs Serve run progress metadata for active local runs.

### Changed

- Update Labs Serve desktop download links to
  `https://www.biosimulant.com/download/desktop`.
- Avoid polling run results from the Labs Serve UI until a run reaches a
  terminal state.
- Accept `biosimulant labs run --no-open` as a compatibility no-op flag.

## [0.0.15] - 2026-06-02

### Added

- Add the embedded open-source Labs Serve UI as the implementation behind
  `biosimulant labs serve`.
- Add Labs Serve API endpoints for lab metadata, local run lifecycle, logs,
  results, cancellation, manifest edits, and layout persistence.
- Add `--no-open` to suppress the default browser launch.

### Changed

- Serve the Labs Serve UI at the root URL (`/`) and report the root URL in JSON
  output.
- Redirect `/ui` and `/ui/` to `/` for one release.
- Build the private React/Vite Labs Serve UI into the Python wheel so users do
  not install a separate UI package.

### Removed

- Remove the old Python-declared SimUI implementation and public
  `biosim.simui` / `biosimulant.simui` modules.
- Remove the top-level `--simui` runner flag and the `biosimulant[ui]` extra.

## [0.0.14] - 2026-06-02

### Changed

- Move SimUI runtime dependencies into the default package install so
  `pipx install biosimulant` supports `biosimulant labs serve` without requiring
  the `biosimulant[ui]` extra.
- Keep `biosimulant[ui]` as a backwards-compatible install extra while updating
  docs and stale-environment error messages to lead with the default install.
- Update backend, desktop, sandbox, and web surfaces to target the next
  `biosimulant` runtime release (`0.0.14`).

## [0.0.13] - 2026-06-02

### Added

- Add shell completion support for the `biosimulant` CLI.
- Add local lab identity handling improvements for source-tree lab workflows.

### Changed

- Focus release instructions and packaging language on the `biosimulant`
  distribution and CLI.
- Split PyPI publishing workflows for clearer release automation.
- Add archive messaging for the legacy `biosim` package.

## [0.0.12] - 2026-06-02

### Added

- Add product extension contracts and command routing for product-owned CLI
  surfaces.
- Add broader registry, workspace, and package-management test coverage.

### Changed

- Rename public package and documentation language from BioSim/Biosim toward
  Biosimulant while preserving compatibility imports and commands.
- Improve package validation and lab manifest package formatting.
- Tighten the coverage gate and tidy wiring builder demo coverage.

## [0.0.11] - 2026-05-30

### Added

- Add the lab-scoped CLI surface for local lab initialization, validation,
  running, serving, packaging, registry lookup, and package repository release
  workflows.
- Add package repository manifest validation/build support under
  `biosimulant labs release`.
- Add input value type handling for `SignalSpec`.

### Changed

- Move public CLI guidance toward lab-scoped commands such as
  `biosimulant labs package`, `biosimulant labs run`, and
  `biosimulant labs serve`.

## [0.0.10] - 2026-05-30

### Changed

- Rename the Python distribution and primary CLI entrypoint to `biosimulant`.
- Preserve the legacy `biosim` import path and `python -m biosim` compatibility
  command for existing model packages.

[Unreleased]: https://github.com/Biosimulant/biosimulant/compare/v0.0.49...HEAD
[0.0.49]: https://github.com/Biosimulant/biosimulant/compare/v0.0.48...v0.0.49
[0.0.48]: https://github.com/Biosimulant/biosimulant/compare/v0.0.47...v0.0.48
[0.0.19]: https://github.com/Biosimulant/biosimulant/compare/v0.0.18...v0.0.19
[0.0.18]: https://github.com/Biosimulant/biosimulant/compare/v0.0.17...v0.0.18
[0.0.17]: https://github.com/Biosimulant/biosimulant/compare/v0.0.16...v0.0.17
[0.0.16]: https://github.com/Biosimulant/biosimulant/compare/v0.0.15...v0.0.16
[0.0.15]: https://github.com/Biosimulant/biosimulant/compare/v0.0.14...v0.0.15
[0.0.14]: https://github.com/Biosimulant/biosimulant/compare/v0.0.13...v0.0.14
[0.0.13]: https://github.com/Biosimulant/biosimulant/compare/v0.0.12...v0.0.13
[0.0.12]: https://github.com/Biosimulant/biosimulant/compare/v0.0.11...v0.0.12
[0.0.11]: https://github.com/Biosimulant/biosimulant/compare/v0.0.10...v0.0.11
[0.0.10]: https://github.com/Biosimulant/biosimulant/releases/tag/v0.0.10
