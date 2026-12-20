"""Headless server admission, explicit local files and reusable environments.

Inspection never imports user model code or executes setup. Preparation is an
explicit execution action. Local receipts describe reproducibility, not a managed
Run or an independently attested scientific result.
"""
from __future__ import annotations

import hashlib
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from .__about__ import __version__
from .pack import PackageError, _loaded_package_from_path, _package_requirements, build_package
from .runtime_setup import plan_for_directory, require_supported_environment

RECEIPT = "server-environment.json"


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


@contextmanager
def local_package(path: Path) -> Iterator[Any]:
    source = path.expanduser().resolve()
    if not source.exists():
        raise PackageError("Choose a downloaded local Lab or .bsilab; preflight does not fetch packages.")
    with tempfile.TemporaryDirectory(prefix="biosim-server-inspect-") as scratch:
        root = Path(scratch)
        package = source
        if source.is_dir():
            package = build_package(source, output_path=root / "lab.bsilab",
                                    package_name="local/server-inspection", version="0.0.0")
        loaded = _loaded_package_from_path(package, unpack_root=root / "unpacked")
        if loaded.package_type != "lab":
            raise PackageError("Server execution requires a Lab package.")
        yield loaded


def software_identity(loaded) -> dict[str, Any]:
    # A resolver would otherwise fetch missing Hub children during inspection.
    # A server kit must carry its entire source closure before it goes offline.
    import yaml
    for path in loaded.payload_root.rglob("lab.y*ml"):
        manifest = yaml.safe_load(path.read_text()) or {}
        if (manifest.get("runtime") or {}).get("environment"):
            raise PackageError("This Lab declares a hosted base/source/lock environment; prepare a verified portable Lab before local server execution.")
        if any((child.get("package") or child.get("lab")) for child in manifest.get("children", []) if isinstance(child, dict)):
            raise PackageError("Vendor package-backed child Labs before server preparation; use labs package --vendor-dependencies.")
    require_supported_environment(loaded.manifest)
    setup = plan_for_directory(loaded.payload_root)
    return {
        "sdk_version": __version__, "platform": sys.platform, "machine": platform.machine(),
        "python_version": str((loaded.manifest.get("runtime") or {}).get("python_version") or
                              f"{sys.version_info.major}.{sys.version_info.minor}"),
        "requirements": _package_requirements(loaded, None),
        "setup_sha256": setup["setup_sha256"] if setup else None,
    }


def read_inputs(path: Path | None) -> dict[str, Any]:
    if path is None:
        return {}
    try:
        value = json.loads(path.expanduser().resolve().read_text())
    except (OSError, ValueError) as exc:
        raise PackageError(f"Invalid run input file: {exc}") from exc
    if not isinstance(value, dict):
        raise PackageError("Run input file must contain a JSON object.")
    unknown = set(value) - {"parameters", "simulation_config", "local_files"}
    if unknown:
        raise PackageError(f"Unsupported run input keys: {', '.join(sorted(unknown))}")
    for key in value:
        if value[key] is None and key != "local_files":
            value[key] = {}
        if not isinstance(value[key], dict):
            raise PackageError(f"Run input {key} must be an object.")
    return value


def normalize_local_files(manifest: Mapping, inputs: dict, base: Path) -> tuple[dict, list[dict]]:
    """Only the explicit local_files section has path semantics; strings elsewhere do not."""
    document = json.loads(json.dumps(inputs))
    for key in ("parameters", "simulation_config", "local_files"):
        if document.get(key) is None and key != "local_files":
            document[key] = {}
        if key in document and not isinstance(document[key], dict):
            raise PackageError(f"Run input {key} must be an object.")
    declared = {item["name"] for item in (manifest.get("io") or {}).get("inputs", [])
                if isinstance(item, dict) and isinstance(item.get("name"), str)}
    aliases = {item["alias"] for item in manifest.get("models", [])
               if isinstance(item, dict) and isinstance(item.get("alias"), str)}
    files = []
    for name, binding in document.pop("local_files", {}).items():
        if isinstance(binding, str):
            binding = {"path": binding}
        if not isinstance(binding, dict) or set(binding) - {"path", "kind"}:
            raise PackageError(f"Invalid local file binding: {name}")
        raw = binding.get("path")
        kind = binding.get("kind", "file")
        if not isinstance(raw, str) or not raw or kind not in {"file", "directory"}:
            raise PackageError(f"Provide a local path and file/directory kind for {name}.")
        target = Path(raw).expanduser()
        target = (target if target.is_absolute() else base / target).resolve()
        if kind == "file":
            if not target.is_file():
                raise PackageError(f"Local input {name} is not a readable file: {target}")
            try:
                with target.open("rb"):
                    pass
            except OSError as exc:
                raise PackageError(f"Cannot read local input {name}: {target}") from exc
        elif not target.is_dir() or not os.access(target, os.R_OK | os.X_OK):
            raise PackageError(f"Local input {name} is not a readable directory: {target}")
        if name in declared:
            config = document.setdefault("simulation_config", {})
            runtime = config.setdefault("runtime", {})
            if not isinstance(runtime, dict):
                raise PackageError("simulation_config.runtime must be an object.")
            initial = runtime.setdefault("initial_inputs", {})
            if not isinstance(initial, dict):
                raise PackageError("runtime.initial_inputs must be an object.")
            # The overlay merge gives later aliases precedence; never silently
            # override an existing declaration with a different input source.
            locations = [initial, document.get("simulation_config", {}).get("initial_inputs", {}),
                         document.get("parameters", {}).get("initial_inputs", {})]
            from .run_overrides import map_initial_inputs
            mapped = map_initial_inputs(manifest, {name: str(target)})
            for location in locations:
                existing = map_initial_inputs(manifest, location)
                for alias, values in mapped.items():
                    if alias in existing and (not isinstance(values, dict) or not isinstance(existing[alias], dict)
                                              or set(values) & set(existing[alias])):
                        raise PackageError(f"Input {name} is supplied both as a value and a local file.")
            initial[name] = str(target)
        elif name.startswith("parameters."):
            reference = name[len("parameters."):]
            candidates = [alias for alias in aliases if reference.startswith(alias + ".")]
            if not candidates:
                raise PackageError(f"Unknown model parameter file binding: {name}")
            alias = max(candidates, key=len)
            keys = reference[len(alias) + 1:].split(".")
            if any(not key or key.startswith("_") for key in keys):
                raise PackageError(f"Invalid parameter file binding: {name}")
            competing = document.get("parameters", {}).get("per_model", {})
            competing = competing.get(alias, {}) if isinstance(competing, dict) else {}
            for key in keys[:-1]:
                competing = competing.get(key, {}) if isinstance(competing, dict) else {}
            if isinstance(competing, dict) and keys[-1] in competing:
                raise PackageError(f"Parameter {name} is supplied twice.")
            parent = document.setdefault("parameters", {}).setdefault(alias, {})
            if not isinstance(parent, dict):
                raise PackageError(f"Conflicting parameter binding: {name}")
            for key in keys[:-1]:
                parent = parent.setdefault(key, {})
                if not isinstance(parent, dict):
                    raise PackageError(f"Conflicting parameter binding: {name}")
            if keys[-1] in parent:
                raise PackageError(f"Parameter {name} is supplied twice.")
            parent[keys[-1]] = str(target)
        else:
            raise PackageError(f"Unknown local file input {name}; use a public input or parameters.MODEL.PARAMETER.")
        files.append({"input": name, "path": str(target), "kind": kind,
                      "size_bytes": target.stat().st_size if kind == "file" else None})
    return document, files


def environment_snapshot(python: Path) -> dict:
    code = ("import importlib.metadata as m,json,platform,sys;"
            "print(json.dumps({'python_version':'.'.join(map(str,sys.version_info[:2])),"
            "'platform':sys.platform,'machine':platform.machine(),"
            "'packages':sorted((d.metadata['Name'].lower().replace('_','-'),d.version) for d in m.distributions())}))")
    try:
        result = subprocess.run([str(python), "-I", "-c", code], capture_output=True, text=True, timeout=30)
        if result.returncode:
            raise ValueError("interpreter failed")
        return json.loads(result.stdout)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        raise PackageError("The prepared environment interpreter cannot be inspected.") from exc


def verify_environment(loaded, environment: Path) -> Path:
    from .managed_runtime import _venv_python_path
    root = environment.expanduser().resolve()
    try:
        receipt = json.loads((root / RECEIPT).read_text())
    except (OSError, ValueError) as exc:
        raise PackageError("Prepared environment receipt is missing; run labs prepare first.") from exc
    expected = software_identity(loaded)
    if receipt.get("status") != "ready" or receipt.get("software") != expected or receipt.get("prefix") != str(root):
        raise PackageError("Prepared environment does not match this Lab software, platform or location.")
    python = _venv_python_path(root)
    if environment_snapshot(python) != receipt.get("installed"):
        raise PackageError("Prepared environment changed after preparation; create a new environment.")
    return python


def prepare_environment(package: Path, environment: Path) -> dict:
    from .dependency_runtime import isolated_environment
    from .managed_runtime import ensure_executor_python
    root = environment.expanduser().resolve()
    source = package.expanduser().resolve()
    if source.is_dir() and root.is_relative_to(source):
        raise PackageError("Keep the prepared environment outside the Lab source directory.")
    with local_package(package) as loaded:
        identity = software_identity(loaded)
        if root.exists():
            verify_environment(loaded, root)
            return {"status": "ready", "environment": str(root), "reused": True}
        root.parent.mkdir(parents=True, exist_ok=True)
        root.mkdir()  # Claim before executing setup; interrupted preparation is never ready.
        (root / RECEIPT).write_text(json.dumps({"status": "preparing", "software": identity}) + "\n")
        try:
            selected = (Path(sys.executable) if identity["python_version"] == f"{sys.version_info.major}.{sys.version_info.minor}"
                        else ensure_executor_python(identity["python_version"]))
            setup = plan_for_directory(loaded.payload_root)
            with isolated_environment(identity["requirements"], python=selected, environment_root=root,
                                      setup=(setup, loaded.payload_root) if setup else None,
                                      dependency_logger=lambda line: print(line, file=sys.stderr)) as python:
                installed = environment_snapshot(python)
                if (dict(installed["packages"]).get("biosimulant") != __version__ or
                        any(installed.get(key) != identity[key] for key in ("python_version", "platform", "machine"))):
                    raise PackageError("Prepared interpreter or SDK does not match the requested Lab software.")
                receipt = {"schema_version": 1, "status": "ready", "prefix": str(root),
                           "software": identity, "installed": installed}
                partial = root / (RECEIPT + ".partial")
                partial.write_text(json.dumps(receipt, sort_keys=True, indent=2) + "\n")
                partial.replace(root / RECEIPT)
        except BaseException:
            (root / RECEIPT).write_text(json.dumps({"status": "failed", "software": identity}) + "\n")
            raise
    return {"status": "ready", "environment": str(root), "reused": False}


def preflight(package: Path, *, inputs_file: Path | None = None, output_dir: Path | None = None,
              prepared_environment: Path | None = None, expected_sha256: str | None = None) -> dict:
    from .execution_capabilities import evaluate_local_execution_capability
    from .run_overrides import apply_run_overrides
    blockers, warnings = [], []
    result = {"command": "labs.preflight", "ready": False, "blockers": blockers, "warnings": warnings}
    try:
        with local_package(package) as loaded:
            if expected_sha256 and (not package.is_file() or file_sha256(package) != expected_sha256.lower()):
                raise PackageError("Package SHA-256 does not match the selected release.")
            normalized, files = normalize_local_files(loaded.manifest, read_inputs(inputs_file),
                                                     inputs_file.expanduser().resolve().parent if inputs_file else Path.cwd())
            manifest = json.loads(json.dumps(loaded.manifest))
            apply_run_overrides(manifest, parameters=normalized.get("parameters"), simulation_config=normalized.get("simulation_config"))
            capability = evaluate_local_execution_capability(manifest)
            blockers.extend(capability["blockers"])
            initial = (manifest.get("runtime") or {}).get("initial_inputs", {})
            for item in (loaded.manifest.get("io") or {}).get("inputs", []):
                if item.get("required") and item.get("default") is None:
                    from .run_overrides import map_initial_inputs
                    mapped = map_initial_inputs(loaded.manifest, {item["name"]: "__probe__"})
                    for alias, values in mapped.items():
                        for port in values if isinstance(values, dict) else []:
                            if not isinstance(initial.get(alias), dict) or initial[alias].get(port) is None:
                                blockers.append({"code": "input_required", "message": f"Provide required input {item['name']}."})
            identity = software_identity(loaded)
            result.update(inputs=files, software=identity, capability=capability)
            if prepared_environment:
                verify_environment(loaded, prepared_environment)
                result["environment"] = "prepared"
            else:
                warnings.append({"code": "environment_not_prepared", "message": "Run labs prepare before offline or scheduled execution; dependency/setup execution has not been checked."})
            if output_dir:
                location = output_dir.expanduser().resolve()
                parent = location
                while not parent.exists():
                    parent = parent.parent
                if location.exists():
                    raise PackageError("Output directory already exists; choose a new run directory.")
                if package.is_dir() and location.is_relative_to(package.expanduser().resolve()):
                    raise PackageError("Run output must be outside the Lab source directory.")
                if not os.access(parent, os.W_OK | os.X_OK):
                    raise PackageError("Output directory is not writable.")
                result["disk_free_bytes"] = shutil.disk_usage(parent).free
    except (PackageError, ValueError, OSError, TypeError) as exc:
        blockers.append({"code": "server_preflight_failed", "message": str(exc)})
    result["ready"] = not blockers
    return result
