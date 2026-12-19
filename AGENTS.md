# Repository Guidelines

This repository is the open-source `biosim` Python library, published on PyPI as `biosimulant`.

## Project Structure & Module Organization
- Source code: `src/biosim/`
  - Core: `BioWorld`, `WorldEvent`, `BioModule`, `BioSignal`
- Examples: `examples/` (e.g., `world_simulation.py`, `basic_usage.py`)
- Tests: `tests/` (pytest; files named `test_*.py`)
- Packaging: `pyproject.toml` (build via Hatchling)

Tip: Import the library as `import biosim`.

## Build, Test, and Development Commands
- Create env and install (zsh-safe): `pip install -e '.[dev]'`
- Run tests: `pytest`
- Coverage: `pytest --cov=biosim --cov-report=term-missing`
- Run examples: `python examples/world_simulation.py`
- Pre-commit hooks: `pre-commit install` then `pre-commit run -a`
- Build distribution (if `build` installed): `python -m build`

## Coding Style & Naming Conventions
- Python 3.10+; 4-space indentation; PEP 8 compliant.
- Use type hints throughout (public APIs and examples).
- Naming: modules/functions `snake_case`, classes/enums `PascalCase` (e.g., `BioWorldEvent`).
- Keep public API minimal and explicit via `__all__` in `biosim`.
- Formatting/linting/tests: pre-commit runs trailing-whitespace, end-of-file, YAML and large-file checks, `detect-secrets` (against `.secrets.baseline`), and the test suite with an 82% coverage minimum (`scripts/precommit_biosim_tests.sh`).

## Testing Guidelines
- Framework: pytest with optional coverage via `pytest-cov`.
- File naming: place tests in `tests/` with `test_*.py`.
- Scope: prefer small, focused tests (API exports, event flow, error paths).
- Examples as tests: mirror minimal usage from `examples/` where helpful.

## Commit & Pull Request Guidelines
- Commit messages: imperative mood, concise subject (≤ 72 chars), body explains why.
- Branching: feature branches (`feat/…`, `fix/…`, `docs/…`) are encouraged.
- PRs should include:
  - Description and motivation; link related issues.
  - What changed and how it’s tested (`pytest` output/coverage).
  - Any docs updates (README/examples).
- CI readiness: ensure `pytest` passes locally and pre-commit hooks are clean.

## Architecture Overview (Brief)
- Orchestration: `BioWorld` advances modules across shared communication windows and routes typed signals between committed boundaries.
- Final propagation: `BioWorld.settle(steps)` performs opt-in zero-time downstream communication turns after a run; it is for report/export/visualisation modules that consume final outputs and must not advance simulation time.
- Events: `WorldEvent` published by `BioWorld`; subscribe via `world.on(...)`.
- Modules: implement the runnable `BioModule` contract and add with `world.add_biomodule(...)`.

### Labs Serve UI (Dev Notes)
- Local lab UI lives behind `biosimulant labs serve` and is served by `biosim.labs_serve`.
- Frontend source is a React/Vite app under `packages/labs-serve-ui` (not published to npm); built assets ship inside the Python wheel.
- The SPA uses `/api/lab`, `/api/runs`, `/api/runs/{id}`, `/api/runs/{id}/results`, and mutation endpoints for local manifest/layout edits.
- VisualSpec JSON contract drives rendering (timeseries, bar, table, image, graph, structure3d, JSON fallback).

## Runtime setup contract

`src/biosim/runtime_setup_contract.py` owns the portable `runtime.setup` contract. Keep setup before Lab dependencies and model imports, outside BioWorld. Validation/preview never executes setup. Changes require real subprocess/cancellation tests. This file is the source of truth for the contract: projects that embed it generate their copies from here, so never hand-edit a generated copy.
