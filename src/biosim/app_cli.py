"""``biosimulant labs app``: validate and test a Lab's ``apps/<slug>/`` folders locally."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from typing import Any

from .app_package_contract import APPS_DIR, app_slugs, lab_ports, validate_tree


class AppCommandError(ValueError):
    pass


def _lab_root(path: Path) -> Path:
    root = path.expanduser().resolve()
    if root.is_file():
        root = root.parent
    if not any((root / name).is_file() for name in ("lab.yaml", "lab.yml")):
        raise AppCommandError(f"Could not find lab.yaml in {root}")
    return root


def _parse_yaml(payload: bytes) -> Any:
    import yaml

    try:
        return yaml.safe_load(payload.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ValueError(str(exc).splitlines()[0]) from exc


def _manifest(root: Path) -> dict[str, Any]:
    for name in ("lab.yaml", "lab.yml"):
        if (root / name).is_file():
            document = _parse_yaml((root / name).read_bytes())
            if not isinstance(document, dict):
                raise AppCommandError(f"{name} must contain a YAML mapping")
            return document
    raise AppCommandError(f"Could not find lab.yaml in {root}")


def _sizes(root: Path) -> dict[str, int]:
    folder = root / APPS_DIR
    if not folder.is_dir():
        return {}
    return {
        path.relative_to(root).as_posix(): path.stat().st_size
        for path in folder.rglob("*")
        if path.is_file() and not path.is_symlink()
    }


def validate_local_apps(lab: Path) -> dict[str, Any]:
    root = _lab_root(lab)
    manifest = _manifest(root)
    sizes = _sizes(root)

    def read(path: str) -> bytes:
        target = (root / path).resolve()
        if root not in target.parents:
            raise AppCommandError(f"Unsafe app path: {path}")
        return target.read_bytes()

    apps, problems = validate_tree(lab_manifest=manifest, sizes=sizes, read=read, parse=_parse_yaml)
    payload = {
        "lab": str(root),
        "valid": not problems,
        "apps": apps,
        "problems": problems,
        "found": app_slugs(sizes),
    }
    if problems:
        first = problems[0]
        where = first["file"] + (f" ({first['field']})" if first.get("field") else "")
        payload["message"] = f"{len(problems)} app problem(s); first: {where}: {first['message']}"
    return payload


def _output_present(name: str, ports: dict[str, dict], outputs: dict[str, Any]) -> bool | None:
    port = ports.get(name.split(".", 1)[0]) or {}
    target = port.get("maps_to")
    if not isinstance(target, str) or "." not in target:
        return None
    module, signal = target.split(".", 1)
    return signal in (outputs.get(module) or {})


def example_run_input(app: dict[str, Any], index: int, lab_root: Path, manifest: dict) -> dict[str, Any]:
    """The run-input overlay for one worked example: its values plus the app's fixed values."""
    examples = app["examples"]
    if not 0 <= index < len(examples):
        raise AppCommandError(f"The app has {len(examples)} example(s); choose 1 to {len(examples)}")
    ports, _ = lab_ports(manifest)
    parameters: dict[str, Any] = dict(app["inputs"]["fixed"])
    local_files: dict[str, str] = {}
    for name, value in examples[index]["inputs"].items():
        if str(ports[name].get("value_type") or "").lower() == "file":
            local_files[name] = str((lab_root / APPS_DIR / app["slug"] / value).resolve())
        else:
            parameters[name] = value
    document: dict[str, Any] = {"parameters": parameters}
    if local_files:
        document["local_files"] = local_files
    return document


def test_local_app(lab: Path, *, slug: str | None, example: int, run) -> dict[str, Any]:
    """Run one worked example and check that every output the app shows was produced.

    ``run(lab_root, run_input_file)`` executes the Lab and returns its result.
    """
    validation = validate_local_apps(lab)
    if not validation["valid"]:
        return {**validation, "tested": False}
    apps = validation["apps"]
    if not apps:
        raise AppCommandError(f"No apps found; add {APPS_DIR}/<app>/app.yaml next to lab.yaml")
    if slug is None:
        if len(apps) > 1:
            raise AppCommandError(f"Choose an app with --app: {', '.join(sorted(apps))}")
        slug = next(iter(apps))
    if slug not in apps:
        raise AppCommandError(f"No app named {slug}; found {', '.join(sorted(apps))}")
    app = apps[slug]
    root = Path(validation["lab"])
    manifest = _manifest(root)
    overlay = example_run_input(app, example - 1, root, manifest)
    with tempfile.TemporaryDirectory(prefix="biosim-app-test-") as temp:
        input_file = Path(temp) / "run-input.json"
        input_file.write_text(json.dumps(overlay), encoding="utf-8")
        result = run(root, input_file)
    _, ports = lab_ports(manifest)
    shown = [item["value"] for item in app["outputs"]["headline"]] + [
        item["render"] for item in app["outputs"]["sections"]
    ]
    checks = []
    for name in shown:
        present = _output_present(name, ports, result.get("outputs") or {})
        checks.append(
            {
                "output": name,
                "state": "produced" if present else ("not_produced" if present is False else "not_checked"),
            }
        )
    return {
        "lab": str(root),
        "app": slug,
        "example": app["examples"][example - 1]["title"],
        "valid": True,
        "tested": True,
        "passed": all(check["state"] != "not_produced" for check in checks),
        "outputs": checks,
        "duration": result.get("duration"),
        **(
            {}
            if all(check["state"] != "not_produced" for check in checks)
            else {"message": "The example ran but did not produce every output the app shows"}
        ),
    }


def print_validation(payload: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, sort_keys=True))
        return
    if not payload["found"]:
        print(f"No apps found in {payload['lab']}; add {APPS_DIR}/<app>/app.yaml next to lab.yaml.")
        return
    if payload["valid"]:
        for slug, app in sorted(payload["apps"].items()):
            print(f"App {slug} is valid: {app['name']} ({len(app['examples'])} example(s)).")
        return
    print(f"{len(payload['problems'])} problem(s) found:")
    for problem in payload["problems"]:
        where = problem["file"] + (f" ({problem['field']})" if problem.get("field") else "")
        print(f"- {where}: {problem['message']}")


def print_test(payload: dict[str, Any], *, json_output: bool) -> None:
    if json_output:
        print(json.dumps(payload, sort_keys=True))
        return
    if not payload.get("tested"):
        print_validation(payload, json_output=False)
        return
    verdict = "passed" if payload["passed"] else "failed"
    print(f"App {payload['app']}, example \"{payload['example']}\": {verdict}.")
    for check in payload["outputs"]:
        print(f"- {check['output']}: {check['state'].replace('_', ' ')}")
