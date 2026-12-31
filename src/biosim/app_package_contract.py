"""Portable, side-effect-free contract for a Lab's ``apps/<slug>/`` folder.

An app is the friendly face of a Lab: its name, look, the inputs it shows, the
results it leads with and worked examples. It lives as files next to
``lab.yaml`` and is released with the Lab. This module validates those files
against the Lab's declared inputs and outputs. It has no dependencies beyond the
standard library: the platform distributes an exact generated copy so its API
can validate without importing biosim, and callers parse YAML themselves.

The schema has no true/false fields; choices are named values.
"""

from __future__ import annotations

import hashlib
import json
import math
import posixpath
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable, Iterable, Mapping
from typing import Any

APP_SCHEMA_VERSION = 1
APPS_DIR = "apps"
APP_FILE = "app.yaml"
CATEGORIES = (
    "microbiology",
    "ecology",
    "chemistry",
    "structure",
    "genomics",
    "physiology",
    "other",
)
DISPLAYS = ("open", "collapsed")
WIDGETS = {
    "number": ("number", "slider", "stepper", "select"),
    "integer": ("number", "slider", "stepper", "select"),
    "string": ("text", "textarea", "select"),
    "boolean": ("switch",),
    "file": ("file", "image"),
}
REPORT_HEADLINE = "headline"
MAX_GROUPS = 8
MAX_CHOICES = 4
MAX_HEADLINE = 4
MAX_SECTIONS = 12
MAX_EXAMPLES = 6
MAX_CONTAINERS = 100
MAX_YAML_BYTES = 64 * 1024
MAX_TEXT_BYTES = 48 * 1024
MAX_LOGO_BYTES = 256 * 1024
MAX_COVER_BYTES = 2 * 1024 * 1024
MAX_EXAMPLE_FILE_BYTES = 20 * 1024 * 1024
LOGO_TYPES = (".svg", ".png")
COVER_TYPES = (".png", ".jpg", ".jpeg", ".webp")
TEXT_TYPES = (".md",)
SLUG_PATTERN = re.compile(r"^[a-z][a-z0-9-]{1,39}$")
_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
_OUTPUT_PATH = re.compile(r"^[A-Za-z0-9_.-]+$")
_TOP_LEVEL = frozenset(
    {
        "schema",
        "name",
        "tagline",
        "category",
        "logo",
        "cover",
        "about",
        "caveats",
        "inputs",
        "outputs",
        "examples",
        "compute",
    }
)
_INPUT_FIELDS = frozenset({"name", "label", "help", "widget", "min", "max", "step", "options"})
_SVG_FORBIDDEN_TAGS = frozenset(
    {"script", "foreignobject", "iframe", "embed", "object", "audio", "video", "animate", "set"}
)


class AppPackageError(ValueError):
    """An app folder failed validation; ``problems`` names each file and field."""

    def __init__(self, problems: list[dict[str, str]]):
        self.problems = problems
        first = problems[0] if problems else {"message": "Invalid app"}
        super().__init__(first["message"])


def app_slugs(paths: Iterable[str]) -> list[str]:
    """The app folders present in a Lab tree, sorted."""
    slugs = set()
    for path in paths:
        parts = path.split("/")
        if len(parts) >= 3 and parts[0] == APPS_DIR and parts[2] == APP_FILE:
            slugs.add(parts[1])
    return sorted(slugs)


def app_file(slug: str) -> str:
    return f"{APPS_DIR}/{slug}/{APP_FILE}"


def is_presentation_path(path: str) -> bool:
    """Files that change how an app looks but never how the Lab runs."""
    return path == "README.md" or path.startswith(f"{APPS_DIR}/")


def runtime_fingerprint(files: Mapping[str, str]) -> str:
    """Digest of everything that can change execution: all files but apps/ and README.md.

    ``files`` maps each Lab path to the sha256 of its content.
    """
    body = {path: digest for path, digest in files.items() if not is_presentation_path(path)}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


class _Problems:
    def __init__(self, file: str):
        self.file = file
        self.items: list[dict[str, str]] = []

    def add(self, field: str, message: str, *, file: str | None = None, input: str | None = None):
        item = {"file": file or self.file, "field": field, "message": message}
        if input is not None:
            item["input"] = input
        self.items.append(item)


def _text(value: Any, *, minimum: int, maximum: int) -> str | None:
    if not isinstance(value, str):
        return None
    value = " ".join(value.split())
    return value if minimum <= len(value) <= maximum else None


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def lab_ports(lab_manifest: Mapping[str, Any]) -> tuple[dict[str, dict], dict[str, dict]]:
    """The Lab's declared inputs and outputs, keyed by name."""
    io = lab_manifest.get("io") if isinstance(lab_manifest.get("io"), Mapping) else {}
    inputs = {
        port["name"]: dict(port)
        for port in io.get("inputs") or []
        if isinstance(port, Mapping) and isinstance(port.get("name"), str)
    }
    outputs = {
        port["name"]: dict(port)
        for port in io.get("outputs") or []
        if isinstance(port, Mapping) and isinstance(port.get("name"), str)
    }
    return inputs, outputs


def _kind(port: Mapping[str, Any]) -> str:
    return str(port.get("value_type") or "string").lower()


def _bounds(port: Mapping[str, Any]) -> tuple[Any, Any]:
    low = port.get("min", port.get("minimum"))
    high = port.get("max", port.get("maximum"))
    return (low if _number(low) else None, high if _number(high) else None)


def _lab_path(slug: str, relative: str) -> str | None:
    """A path inside the app folder, or None when it escapes it."""
    if not isinstance(relative, str) or not relative or relative.startswith("/"):
        return None
    joined = posixpath.normpath(posixpath.join(APPS_DIR, slug, relative))
    return joined if joined.startswith(f"{APPS_DIR}/{slug}/") else None


def svg_problems(payload: bytes) -> list[str]:
    """Why an SVG is unsafe to show inline; empty when it is safe."""
    text = payload.decode("utf-8", errors="replace")
    lowered = text.lower()
    if "<!doctype" in lowered or "<!entity" in lowered:
        return ["We can't use this logo safely because it declares a DOCTYPE or entities. Save it as a plain SVG, or use a PNG."]
    try:
        root = ElementTree.fromstring(payload)
    except ElementTree.ParseError:
        return ["We can't open this logo. Save it again as an SVG, or use a PNG."]
    if not root.tag.lower().endswith("svg"):
        return ["This logo isn't really an SVG. Save it again as an SVG, or use a PNG."]
    problems = []
    for element in root.iter():
        tag = element.tag.rsplit("}", 1)[-1].lower()
        if tag in _SVG_FORBIDDEN_TAGS:
            problems.append(f"We can't use this logo safely because it contains <{tag}>. Save it as a plain SVG, or use a PNG.")
        for name, value in element.attrib.items():
            local = name.rsplit("}", 1)[-1].lower()
            if local.startswith("on"):
                problems.append(f"We can't use this logo safely because it uses {local}. Save it as a plain SVG, or use a PNG.")
            if local == "href" and not (value.startswith("#") or value.startswith("data:image/")):
                problems.append("We can't use this logo safely because it links to something outside the file. Save it as a plain SVG, or use a PNG.")
            if "url(" in value.lower() and "url(#" not in value.lower().replace(" ", ""):
                problems.append("We can't use this logo safely because it loads something from outside the file. Save it as a plain SVG, or use a PNG.")
        if tag == "style" and element.text and ("@import" in element.text or "url(" in element.text):
            problems.append("We can't use this logo safely because it loads something from outside the file. Save it as a plain SVG, or use a PNG.")
    return sorted(set(problems))


def _file_field(
    problems: _Problems,
    field: str,
    value: Any,
    *,
    slug: str,
    sizes: Mapping[str, int],
    types: tuple[str, ...],
    maximum: int,
) -> str | None:
    if value is None:
        return None
    path = _lab_path(slug, value)
    if path is None:
        problems.add(field, f"The {field} must be a file in apps/{slug}/.")
        return None
    if path not in sizes:
        problems.add(field, f"We can't find the {field} file {value}. Add it again.")
        return None
    if not path.lower().endswith(types):
        problems.add(field, f"The {field} has to be one of these: {', '.join(types)}.")
        return None
    if sizes[path] > maximum:
        problems.add(field, f"The {field} file is too big. Keep it under {maximum // 1024} KB.")
        return None
    return value


def _input_entry(
    problems: _Problems,
    field: str,
    entry: Any,
    ports: Mapping[str, Mapping[str, Any]],
) -> dict[str, Any] | None:
    if isinstance(entry, str):
        entry = {"name": entry}
    if not isinstance(entry, Mapping):
        problems.add(field, "Each input needs a name.")
        return None
    unknown = sorted(set(entry) - _INPUT_FIELDS)
    if unknown:
        problems.add(f"{field}.{unknown[0]}", f'We don\'t know the setting "{unknown[0]}". Check the spelling or remove it.')
    name = entry.get("name")
    if not isinstance(name, str) or name not in ports:
        problems.add(
            f"{field}.name",
            f'This Lab has no input called "{name}".',
            input=str(name),
        )
        return None
    port = ports[name]
    kind = _kind(port)
    if kind not in WIDGETS:
        problems.add(field, f'Apps can\'t show "{name}" (its type is {kind}). Set its value yourself, or hide it.', input=name)
        return None
    result: dict[str, Any] = {"name": name}
    for key, limit in (("label", 60), ("help", 280)):
        if key in entry:
            value = _text(entry[key], minimum=1, maximum=limit)
            if value is None:
                problems.add(f"{field}.{key}", f"The {key} is empty or too long. Keep it to {limit} characters.", input=name)
            else:
                result[key] = value
    widget = entry.get("widget")
    if widget is not None:
        if widget not in WIDGETS[kind]:
            problems.add(
                f"{field}.widget",
                f'"{name}" can be shown as: {", ".join(WIDGETS[kind])}.',
                input=name,
            )
        else:
            result["widget"] = widget
    if kind == "file":
        if widget is None:
            fmt = str(port.get("format") or "").lower()
            result["widget"] = "image" if fmt in {"png", "jpg", "jpeg", "image"} else "file"
    low, high = _bounds(port)
    for key in ("min", "max", "step"):
        if key not in entry:
            continue
        value = entry[key]
        if kind not in {"number", "integer"} or not _number(value):
            problems.add(f"{field}.{key}", f"The {key} has to be a number, and only works for number inputs.", input=name)
            continue
        if key == "step" and value <= 0:
            problems.add(f"{field}.step", "The step has to be more than 0.", input=name)
            continue
        if key != "step" and ((low is not None and value < low) or (high is not None and value > high)):
            problems.add(
                f"{field}.{key}",
                f'The {key} for "{name}" goes past what the Lab allows.',
                input=name,
            )
            continue
        result[key] = value
    if "min" in result and "max" in result and result["min"] > result["max"]:
        problems.add(f"{field}.min", f'The lowest value for "{name}" is higher than the highest.', input=name)
    if result.get("widget") == "slider" and (
        result.get("min", low) is None or result.get("max", high) is None
    ):
        problems.add(f"{field}.widget", f'Set a lowest and highest value for the "{name}" slider.', input=name)
    if "options" in entry:
        options = entry["options"]
        allowed = port.get("allowed_values")
        if not isinstance(options, list) or not options:
            problems.add(f"{field}.options", "Add at least one choice.", input=name)
        elif isinstance(allowed, list) and any(option not in allowed for option in options):
            problems.add(
                f"{field}.options",
                f'The Lab doesn\'t allow some of the choices for "{name}".',
                input=name,
            )
        else:
            result["options"] = list(options)
    if result.get("widget") == "select" and not (
        result.get("options") or isinstance(port.get("allowed_values"), list)
    ):
        problems.add(f"{field}.widget", f'Add some choices for "{name}".', input=name)
    return result


def _inputs(problems: _Problems, raw: Any, ports: Mapping[str, Mapping[str, Any]]):
    groups: list[dict[str, Any]] = []
    fixed: dict[str, Any] = {}
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        problems.add("inputs", "The inputs part of the app file is written wrong. It should have groups and fixed.")
        return groups, fixed, []
    unknown = sorted(set(raw) - {"groups", "fixed", "choices"})
    if unknown:
        problems.add(f"inputs.{unknown[0]}", f'We don\'t know the setting "{unknown[0]}". Check the spelling or remove it.')
    seen: set[str] = set()
    raw_groups = raw.get("groups") or []
    if not isinstance(raw_groups, list) or len(raw_groups) > MAX_GROUPS:
        problems.add("inputs.groups", f"The app can have up to {MAX_GROUPS} groups of inputs, written as a list.")
        raw_groups = []
    for index, group in enumerate(raw_groups):
        field = f"inputs.groups[{index}]"
        if not isinstance(group, Mapping):
            problems.add(field, "Each group needs a title and some inputs.")
            continue
        title = _text(group.get("title"), minimum=1, maximum=60)
        if title is None:
            problems.add(f"{field}.title", "Give each group a title, up to 60 characters.")
        display = group.get("display", "open")
        if display not in DISPLAYS:
            problems.add(f"{field}.display", f"A group can be: {', '.join(DISPLAYS)}.")
            display = "open"
        entries = []
        for position, entry in enumerate(group.get("inputs") or []):
            item = _input_entry(problems, f"{field}.inputs[{position}]", entry, ports)
            if item is None:
                continue
            if item["name"] in seen:
                problems.add(
                    f"{field}.inputs[{position}]",
                    f'"{item["name"]}" is there twice. Remove one.',
                    input=item["name"],
                )
                continue
            seen.add(item["name"])
            entries.append(item)
        if not entries:
            problems.add(f"{field}.inputs", "This group is empty. Add an input or remove the group.")
        groups.append({"title": title or "", "display": display, "inputs": entries})
    raw_fixed = raw.get("fixed") or {}
    if not isinstance(raw_fixed, Mapping):
        problems.add("inputs.fixed", "The fixed values are written wrong. Give each input name a value.")
        raw_fixed = {}
    for name, value in raw_fixed.items():
        field = f"inputs.fixed.{name}"
        port = ports.get(name)
        if port is None:
            problems.add(field, f'This Lab has no input called "{name}".', input=str(name))
            continue
        if name in seen:
            problems.add(field, f'Choose one for "{name}": people fill it in, or you set it.', input=name)
            continue
        kind = _kind(port)
        if kind == "file" or isinstance(value, (list, dict)) or value is None:
            problems.add(field, "You can only set a value for number, text and yes/no inputs.", input=name)
            continue
        if kind in {"number", "integer"} and not _number(value):
            problems.add(field, f'"{name}" has to be a number.', input=name)
            continue
        low, high = _bounds(port)
        if _number(value) and ((low is not None and value < low) or (high is not None and value > high)):
            problems.add(field, f'The value you set for "{name}" goes past what the Lab allows.', input=name)
            continue
        allowed = port.get("allowed_values")
        if isinstance(allowed, list) and value not in allowed:
            problems.add(field, f'The Lab doesn\'t allow the value you set for "{name}".', input=name)
            continue
        fixed[name] = value
    for name, port in ports.items():
        if name in seen or name in fixed or port.get("advanced"):
            continue
        if port.get("required"):
            problems.add(
                "inputs.groups",
                f'The Lab needs "{name}". Let people fill it in, or set it yourself.',
                input=name,
            )
    return groups, fixed, _choices(problems, raw.get("choices"), groups, ports)


def _blank(value: Any) -> bool:
    return value is None or value == ""


def _choice_option(
    problems: _Problems, field: str, group: Mapping[str, Any], ports: Mapping[str, Mapping[str, Any]]
) -> dict[str, Any]:
    """One way to fill a choice in. ``needs`` are its inputs that start empty: filling one in uses this way."""
    names = [item["name"] for item in group["inputs"]]
    for name in names:
        # A file is needed unless lab.yaml says otherwise, so a choice asks it to.
        if ports[name].get("required", _kind(ports[name]) == "file"):
            problems.add(
                field,
                f'The Lab always needs "{name}", so it can\'t be part of a choice. Set required: false for it in lab.yaml.',
                input=name,
            )
    needs = [name for name in names if _blank(ports[name].get("default"))]
    if names and not needs:
        problems.add(
            field,
            f'Every input in "{group["title"]}" already has a value, so we can\'t tell when people use it. '
            "Add an input that starts empty.",
        )
    return {"title": group["title"], "inputs": names, "needs": needs}


def _choices(
    problems: _Problems,
    raw: Any,
    groups: list[dict[str, Any]],
    ports: Mapping[str, Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Groups people pick one of: the form shows only that group, and a run takes only its inputs."""
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_CHOICES:
        problems.add("inputs.choices", f"The app can have up to {MAX_CHOICES} choices, written as a list.")
        return []
    choices: list[dict[str, Any]] = []
    used: set[str] = set()
    for index, item in enumerate(raw):
        field = f"inputs.choices[{index}]"
        if not isinstance(item, Mapping):
            problems.add(field, "Each choice needs a title and the groups to pick from.")
            continue
        unknown = sorted(set(item) - {"title", "groups"})
        if unknown:
            problems.add(f"{field}.{unknown[0]}", f'We don\'t know the setting "{unknown[0]}". Check the spelling or remove it.')
        title = _text(item.get("title"), minimum=1, maximum=60)
        if title is None:
            problems.add(f"{field}.title", "Give each choice a title, up to 60 characters.")
        names = item.get("groups")
        if not isinstance(names, list) or len(names) < 2:
            problems.add(f"{field}.groups", "A choice needs at least two groups to pick from.")
            continue
        options = []
        for position, name in enumerate(names):
            at = f"{field}.groups[{position}]"
            text = _text(name, minimum=1, maximum=60)
            matches = [group for group in groups if text and group["title"] == text]
            if len(matches) != 1:
                problems.add(at, "Name one of this app's groups by its title. Each title has to be different.")
                continue
            if text in used:
                problems.add(at, f'"{text}" is already in a choice. Remove one.')
                continue
            used.add(text)
            options.append(_choice_option(problems, at, matches[0], ports))
        choices.append({"title": title or "", "options": options})
    return choices


def _output_name(value: Any, outputs: Mapping[str, Any]) -> bool:
    return (
        isinstance(value, str)
        and bool(_OUTPUT_PATH.fullmatch(value))
        and value.split(".", 1)[0] in outputs
    )


def _outputs(problems: _Problems, raw: Any, outputs: Mapping[str, Mapping[str, Any]]):
    if raw is None:
        raw = {}
    if not isinstance(raw, Mapping):
        problems.add("outputs", "The outputs part of the app file is written wrong. It should have headline, sections and report.")
        return {"headline": [], "sections": [], "report": []}
    unknown = sorted(set(raw) - {"headline", "sections", "report"})
    if unknown:
        problems.add(f"outputs.{unknown[0]}", f'We don\'t know the setting "{unknown[0]}". Check the spelling or remove it.')
    headline = []
    raw_headline = raw.get("headline") or []
    if not isinstance(raw_headline, list) or len(raw_headline) > MAX_HEADLINE:
        problems.add("outputs.headline", f"You can have up to {MAX_HEADLINE} headline results, written as a list.")
        raw_headline = []
    for index, item in enumerate(raw_headline):
        field = f"outputs.headline[{index}]"
        item = {"value": item} if isinstance(item, str) else item
        if not isinstance(item, Mapping) or not _output_name(item.get("value"), outputs):
            problems.add(field, "This headline result isn't in the Lab. Remove it or pick another.")
            continue
        entry = {"value": item["value"]}
        for key, limit in (("label", 40), ("unit", 20)):
            if key in item:
                text = _text(item[key], minimum=1, maximum=limit)
                if text is None:
                    problems.add(f"{field}.{key}", f"The {key} is empty or too long. Keep it to {limit} characters.")
                else:
                    entry[key] = text
        headline.append(entry)
    sections = []
    raw_sections = raw.get("sections") or []
    if not isinstance(raw_sections, list) or len(raw_sections) > MAX_SECTIONS:
        problems.add("outputs.sections", f"You can have up to {MAX_SECTIONS} sections, written as a list.")
        raw_sections = []
    for index, item in enumerate(raw_sections):
        field = f"outputs.sections[{index}]"
        item = {"render": item} if isinstance(item, str) else item
        if not isinstance(item, Mapping) or not _output_name(item.get("render"), outputs):
            problems.add(field, "This section's result isn't in the Lab. Remove it or pick another.")
            continue
        entry = {"render": item["render"]}
        if "title" in item:
            title = _text(item["title"], minimum=1, maximum=60)
            if title is None:
                problems.add(f"{field}.title", "The title is empty or too long. Keep it to 60 characters.")
            else:
                entry["title"] = title
        sections.append(entry)
    report = []
    for index, item in enumerate(raw.get("report") or []):
        if item == REPORT_HEADLINE or _output_name(item, outputs):
            report.append(item)
        else:
            problems.add(f"outputs.report[{index}]", "This report result isn't in the Lab. Remove it or pick another.")
    return {"headline": headline, "sections": sections, "report": report}


def _examples(
    problems: _Problems,
    raw: Any,
    *,
    slug: str,
    ports: Mapping[str, Mapping[str, Any]],
    fixed: Mapping[str, Any],
    choices: Iterable[Mapping[str, Any]],
    sizes: Mapping[str, int],
):
    examples = []
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_EXAMPLES:
        problems.add("examples", f"Add at least one example, and no more than {MAX_EXAMPLES}. We test the app with the first one.")
        return examples
    for index, item in enumerate(raw):
        field = f"examples[{index}]"
        if not isinstance(item, Mapping):
            problems.add(field, "Each example needs a title and inputs.")
            continue
        title = _text(item.get("title"), minimum=1, maximum=80)
        if title is None:
            problems.add(f"{field}.title", "Give each example a title, up to 80 characters.")
        values = item.get("inputs") or {}
        if not isinstance(values, Mapping):
            problems.add(f"{field}.inputs", "This example's inputs are written wrong. Give each input name a value.")
            continue
        result: dict[str, Any] = {}
        for name, value in values.items():
            port = ports.get(name)
            if port is None:
                problems.add(
                    f"{field}.inputs.{name}",
                    f'This Lab has no input called "{name}".',
                    input=str(name),
                )
                continue
            if name in fixed:
                problems.add(f"{field}.inputs.{name}", f'You already set "{name}" for everyone. Remove it from this example.', input=name)
                continue
            if _kind(port) == "file":
                path = _lab_path(slug, value) if isinstance(value, str) else None
                if path is None or path not in sizes:
                    problems.add(
                        f"{field}.inputs.{name}",
                        f'We can\'t find the example file for "{name}". Add it again in apps/{slug}/.',
                        input=name,
                    )
                    continue
                if sizes[path] > MAX_EXAMPLE_FILE_BYTES:
                    problems.add(f"{field}.inputs.{name}", "This example file is too big. Keep it under 20 MB.", input=name)
                    continue
            result[name] = value
        for name, port in ports.items():
            if (
                port.get("required")
                and port.get("default") is None
                and name not in fixed
                and name not in result
            ):
                problems.add(f"{field}.inputs", f'Fill in "{name}" for this example.', input=name)
        for choice in choices:
            filled = [
                option
                for option in choice["options"]
                if any(not _blank(values.get(need)) for need in option["needs"])
            ]
            if len(filled) != 1:
                names = ", ".join(option["title"] for option in choice["options"])
                problems.add(f"{field}.inputs", f"Fill in exactly one of these for this example: {names}.")
        examples.append({"title": title or "", "inputs": result})
    return examples


def _compute(problems: _Problems, raw: Any) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, Mapping):
        problems.add("compute", "The compute part of the app file is written wrong. It should have profile and max_containers.")
        return {}
    unknown = sorted(set(raw) - {"profile", "max_containers"})
    if unknown:
        problems.add(f"compute.{unknown[0]}", f'We don\'t know the setting "{unknown[0]}". Check the spelling or remove it.')
    result: dict[str, Any] = {}
    if "profile" in raw:
        if not isinstance(raw["profile"], str) or not raw["profile"]:
            problems.add("compute.profile", "Pick a compute size.")
        else:
            result["profile"] = raw["profile"]
    if "max_containers" in raw:
        value = raw["max_containers"]
        if type(value) is not int or not 1 <= value <= MAX_CONTAINERS:
            problems.add("compute.max_containers", f"Choose from 1 to {MAX_CONTAINERS} runs at the same time.")
        else:
            result["max_containers"] = value
    return result


def validate_app(
    slug: str,
    document: Any,
    *,
    lab_manifest: Mapping[str, Any],
    sizes: Mapping[str, int],
    read: Callable[[str], bytes],
) -> dict[str, Any]:
    """Validate one parsed ``apps/<slug>/app.yaml``; return its normalized form.

    ``sizes`` maps every Lab path to its size in bytes; ``read`` returns a file's
    bytes and is called only for the logo. Raises AppPackageError listing every
    problem with the file and field it is in.
    """
    file = app_file(slug)
    problems = _Problems(file)
    if not SLUG_PATTERN.fullmatch(slug):
        problems.add("", "Name the app folder with small letters, numbers and dashes (2 to 40).", file=f"{APPS_DIR}/{slug}/")
    if sizes.get(file, 0) > MAX_YAML_BYTES:
        problems.add("", "The app file is too big. Keep app.yaml under 64 KB.")
    if not isinstance(document, Mapping):
        problems.add("", "We can't read the app file. app.yaml should be a list of settings, like name: My app.")
        raise AppPackageError(problems.items)
    unknown = sorted(set(document) - _TOP_LEVEL)
    for key in unknown:
        problems.add(key, f'We don\'t know the setting "{key}". Check the spelling or remove it.')
    schema = document.get("schema", APP_SCHEMA_VERSION)
    if schema != APP_SCHEMA_VERSION:
        problems.add("schema", f"This app file is for a different version. Set schema to {APP_SCHEMA_VERSION}.")
    name = _text(document.get("name"), minimum=3, maximum=60)
    if name is None:
        problems.add("name", "Give your app a name, 3 to 60 characters long.")
    tagline = _text(document.get("tagline"), minimum=1, maximum=120) if "tagline" in document else None
    if "tagline" in document and tagline is None:
        problems.add("tagline", "Keep the tagline to 120 characters.")
    category = document.get("category", "other")
    if category not in CATEGORIES:
        problems.add("category", f"Pick one of these fields: {', '.join(CATEGORIES)}.")
        category = "other"
    logo = _file_field(
        problems, "logo", document.get("logo"), slug=slug, sizes=sizes, types=LOGO_TYPES, maximum=MAX_LOGO_BYTES
    )
    if logo is not None and logo.lower().endswith(".svg"):
        for message in svg_problems(read(_lab_path(slug, logo) or "")):
            problems.add("logo", message)
    cover = _file_field(
        problems, "cover", document.get("cover"), slug=slug, sizes=sizes, types=COVER_TYPES, maximum=MAX_COVER_BYTES
    )
    about_default = "README.md" if f"{APPS_DIR}/{slug}/README.md" in sizes else None
    about = _file_field(
        problems,
        "about",
        document.get("about", about_default),
        slug=slug,
        sizes=sizes,
        types=TEXT_TYPES,
        maximum=MAX_TEXT_BYTES,
    )
    caveats = _file_field(
        problems, "caveats", document.get("caveats"), slug=slug, sizes=sizes, types=TEXT_TYPES, maximum=MAX_TEXT_BYTES
    )
    ports, outputs = lab_ports(lab_manifest)
    groups, fixed, choices = _inputs(problems, document.get("inputs"), ports)
    shaped = _outputs(problems, document.get("outputs"), outputs)
    examples = _examples(
        problems, document.get("examples"), slug=slug, ports=ports, fixed=fixed, choices=choices, sizes=sizes
    )
    compute = _compute(problems, document.get("compute"))
    if problems.items:
        raise AppPackageError(problems.items)
    return {
        "schema": APP_SCHEMA_VERSION,
        "slug": slug,
        "name": name,
        "tagline": tagline,
        "category": category,
        "logo": logo,
        "cover": cover,
        "about": about,
        "caveats": caveats,
        "inputs": {"groups": groups, "fixed": fixed, **({"choices": choices} if choices else {})},
        "outputs": shaped,
        "examples": examples,
        "compute": compute,
    }


def validate_tree(
    *,
    lab_manifest: Mapping[str, Any],
    sizes: Mapping[str, int],
    read: Callable[[str], bytes],
    parse: Callable[[bytes], Any],
) -> tuple[dict[str, dict[str, Any]], list[dict[str, str]]]:
    """Validate every app folder in a Lab tree.

    Returns the normalized apps by slug and every problem found. ``parse`` turns
    YAML bytes into a document and raises ValueError on malformed YAML.
    """
    apps: dict[str, dict[str, Any]] = {}
    problems: list[dict[str, str]] = []
    for path in sizes:
        parts = path.split("/")
        if parts[0] == APPS_DIR and len(parts) == 2:
            problems.append(
                {"file": path, "field": "", "message": f"Move this file into the app's own folder, like {APPS_DIR}/my-app/."}
            )
    for slug in app_slugs(sizes):
        file = app_file(slug)
        try:
            document = parse(read(file))
        except ValueError as exc:
            problems.append({"file": file, "field": "", "message": f"There's a typo in the app file, so we can't read it. {exc}"})
            continue
        try:
            apps[slug] = validate_app(slug, document, lab_manifest=lab_manifest, sizes=sizes, read=read)
        except AppPackageError as exc:
            problems.extend(exc.problems)
    return apps, problems
