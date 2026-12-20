from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from biosim.app_cli import example_run_input, validate_local_apps
from biosim.app_cli import test_local_app as run_app_test
from biosim.app_package_contract import (
    AppPackageError,
    app_slugs,
    runtime_fingerprint,
    svg_problems,
    validate_app,
    validate_tree,
)

LAB = {
    "io": {
        "inputs": [
            {"name": "plate_image", "value_type": "file", "format": "png", "required": True, "maps_to": "counter.image"},
            {"name": "threshold", "value_type": "number", "min": 0, "max": 1, "default": 0.5, "maps_to": "counter.threshold"},
            {"name": "min_area_px", "value_type": "integer", "min": 1, "max": 500, "default": 10, "maps_to": "counter.min_area"},
            {"name": "medium", "value_type": "string", "allowed_values": ["LB", "TSA"], "default": "LB", "maps_to": "counter.medium"},
        ],
        "outputs": [
            {"name": "colony_count", "maps_to": "counter.count"},
            {"name": "overlay_image", "maps_to": "counter.overlay"},
        ],
    }
}

LOGO = b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>'


def document(**changes):
    base = {
        "name": "Plate colony counter",
        "tagline": "Count colonies on an agar plate photo",
        "category": "microbiology",
        "logo": "logo.svg",
        "inputs": {
            "groups": [
                {"title": "Your plate", "inputs": ["plate_image"]},
                {
                    "title": "Detection",
                    "display": "collapsed",
                    "inputs": [{"name": "threshold", "widget": "slider", "min": 0.1, "max": 0.9, "step": 0.05}],
                },
            ],
            "fixed": {"min_area_px": 12},
        },
        "outputs": {
            "headline": [{"value": "colony_count", "label": "Colonies"}],
            "sections": [{"render": "overlay_image"}],
            "report": ["headline", "overlay_image"],
        },
        "examples": [{"title": "E. coli on LB", "inputs": {"plate_image": "examples/plate.png", "threshold": 0.45}}],
        "compute": {"profile": "standard", "max_containers": 2},
    }
    base.update(changes)
    return base


SIZES = {
    "lab.yaml": 100,
    "apps/colony-counter/app.yaml": 500,
    "apps/colony-counter/logo.svg": len(LOGO),
    "apps/colony-counter/README.md": 40,
    "apps/colony-counter/examples/plate.png": 2048,
}


def files(extra: dict[str, bytes] | None = None):
    content = {"apps/colony-counter/logo.svg": LOGO, **(extra or {})}
    return lambda path: content[path]


def validate(doc, sizes=SIZES, read=None):
    return validate_app("colony-counter", doc, lab_manifest=LAB, sizes=sizes, read=read or files())


def problems(doc, **kwargs):
    with pytest.raises(AppPackageError) as caught:
        validate(doc, **kwargs)
    return caught.value.problems


def test_valid_app_is_normalized():
    app = validate(document())
    assert app["name"] == "Plate colony counter"
    assert app["about"] == "README.md"  # the app folder's README is its About tab
    assert app["inputs"]["groups"][1]["display"] == "collapsed"
    assert app["inputs"]["groups"][0]["inputs"][0]["widget"] == "image"
    assert app["inputs"]["fixed"] == {"min_area_px": 12}
    assert app["compute"] == {"profile": "standard", "max_containers": 2}


def test_unknown_input_names_file_field_and_input():
    found = problems(document(inputs={"groups": [{"title": "Plate", "inputs": ["plate_image", "colour"]}]}))
    assert {
        "file": "apps/colony-counter/app.yaml",
        "field": "inputs.groups[0].inputs[1].name",
        "message": "Input 'colour' is not declared in lab.yaml io.inputs",
        "input": "colour",
    } in found


def test_unknown_setting_and_booleans_are_refused():
    found = problems(document(featured=True))
    assert found[0]["field"] == "featured"
    group = {"title": "Detection", "display": True, "inputs": ["threshold"]}
    found = problems(document(inputs={"groups": [{"title": "Plate", "inputs": ["plate_image"]}, group]}))
    assert any(item["field"] == "inputs.groups[1].display" for item in found)


def test_bounds_may_only_narrow_the_lab():
    group = {"title": "Detection", "inputs": [{"name": "threshold", "min": -1}]}
    found = problems(document(inputs={"groups": [{"title": "Plate", "inputs": ["plate_image"]}, group]}))
    assert found[0]["field"] == "inputs.groups[1].inputs[0].min"
    found = problems(document(inputs={"groups": [{"title": "Plate", "inputs": ["plate_image"]}], "fixed": {"medium": "MRS"}}))
    assert found[0]["message"] == "The fixed value for medium is not an allowed value"


def test_required_input_without_default_must_be_shown():
    found = problems(document(inputs={"groups": [{"title": "Detection", "inputs": ["threshold"]}]}))
    assert any(item.get("input") == "plate_image" and item["field"] == "inputs.groups" for item in found)


def test_examples_are_required_and_files_must_exist():
    assert problems(document(examples=[]))[0]["field"] == "examples"
    found = problems(document(examples=[{"title": "Missing", "inputs": {"plate_image": "examples/none.png"}}]))
    assert found[0]["field"] == "examples[0].inputs.plate_image"
    found = problems(document(examples=[{"title": "Escape", "inputs": {"plate_image": "../../lab.yaml"}}]))
    assert found[0]["field"] == "examples[0].inputs.plate_image"


def test_outputs_must_be_declared():
    found = problems(document(outputs={"headline": ["growth_rate"]}))
    assert found[0]["field"] == "outputs.headline[0]"


@pytest.mark.parametrize(
    "svg",
    [
        b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
        b'<svg xmlns="http://www.w3.org/2000/svg" onload="x()"/>',
        b'<svg xmlns="http://www.w3.org/2000/svg" xmlns:x="http://www.w3.org/1999/xlink"><image x:href="https://e.com/a.png"/></svg>',
        b'<?xml version="1.0"?><!DOCTYPE svg [<!ENTITY a "b">]><svg xmlns="http://www.w3.org/2000/svg"/>',
        b"not svg",
    ],
)
def test_unsafe_logos_are_refused(svg):
    assert svg_problems(svg)
    found = problems(document(), read=files({"apps/colony-counter/logo.svg": svg}))
    assert found[0]["field"] == "logo"


def test_safe_logo_passes():
    assert svg_problems(LOGO) == []


def test_tree_reports_yaml_errors_and_loose_files():
    content = {"apps/broken/app.yaml": b"name: [", "apps/stray.yaml": b""}

    def parse(payload):
        try:
            return yaml.safe_load(payload)
        except yaml.YAMLError as exc:
            raise ValueError("bad") from exc

    apps, found = validate_tree(
        lab_manifest=LAB,
        sizes={path: len(value) for path, value in content.items()},
        read=content.__getitem__,
        parse=parse,
    )
    assert apps == {}
    assert {item["file"] for item in found} == {"apps/broken/app.yaml", "apps/stray.yaml"}


def test_runtime_fingerprint_ignores_presentation_files():
    base = {"lab.yaml": "a", "model/run.py": "b", "README.md": "c", "apps/x/app.yaml": "d"}
    assert runtime_fingerprint(base) == runtime_fingerprint({**base, "README.md": "z", "apps/x/logo.svg": "e"})
    assert runtime_fingerprint(base) != runtime_fingerprint({**base, "model/run.py": "changed"})
    assert app_slugs(base) == ["x"]


def write_lab(root: Path, app: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "lab.yaml").write_text(yaml.safe_dump(LAB))
    folder = root / "apps" / "colony-counter"
    (folder / "examples").mkdir(parents=True)
    (folder / "app.yaml").write_text(yaml.safe_dump(app))
    (folder / "logo.svg").write_bytes(LOGO)
    (folder / "README.md").write_text("# Colony counter\n")
    (folder / "examples" / "plate.png").write_bytes(b"\x89PNG")
    return root


def test_cli_validation_and_example_overlay(tmp_path):
    root = write_lab(tmp_path, document())
    payload = validate_local_apps(root)
    assert payload["valid"] and payload["found"] == ["colony-counter"]
    overlay = example_run_input(payload["apps"]["colony-counter"], 0, root, LAB)
    assert overlay["parameters"] == {"min_area_px": 12, "threshold": 0.45}
    assert overlay["local_files"]["plate_image"].endswith("apps/colony-counter/examples/plate.png")


def test_cli_test_checks_shown_outputs(tmp_path):
    root = write_lab(tmp_path, document())
    seen = {}

    def run(lab_root, input_file):
        seen["input"] = json.loads(Path(input_file).read_text())
        return {"outputs": {"counter": {"count": {}}}, "duration": 1}

    payload = run_app_test(root, slug=None, example=1, run=run)
    assert seen["input"]["parameters"]["threshold"] == 0.45
    assert payload["passed"] is False
    assert {item["output"]: item["state"] for item in payload["outputs"]} == {
        "colony_count": "produced",
        "overlay_image": "not_produced",
    }


def test_cli_entry_point(tmp_path, capsys):
    from biosim.__main__ import main

    root = write_lab(tmp_path, document())
    main(["labs", "app", "validate", str(root)])
    assert "App colony-counter is valid" in capsys.readouterr().out
    write_lab(tmp_path / "bad", document(category="botany"))
    with pytest.raises(SystemExit):
        main(["labs", "app", "validate", str(tmp_path / "bad")])
    assert "category must be one of" in capsys.readouterr().out
