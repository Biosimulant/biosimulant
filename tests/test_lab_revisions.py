"""Revision references, lockfile v2, and `labs push` (publishing removed)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from biosim import hub as hub_module
from biosim.pack import (
    PackageError,
    build_package,
    lab_lock_document,
    parse_lab_lock,
    prepare_lab_package,
    validate_lab_source,
)
from biosim.registry import (
    PublicRegistryClient,
    RegistryError,
    RegistryNotFoundError,
    is_revision_ref,
    parse_package_reference,
    reference_version_kind,
)
from biosimulant.__main__ import main as canonical_main
from tests.test_pack import _write_child_output_lab, _write_lab

SHA = "0123456789abcdef" * 4


@pytest.mark.parametrize(
    ("reference", "version", "kind"),
    [
        ("demo/lab@r12", "r12", "revision_sequence"),
        ("demo/lab@r0", "r0", "revision_sequence"),
        ("demo/lab@deadbeef", "deadbeef", "revision_id"),
        (f"demo/lab@{SHA}", SHA, "revision_id"),
        ("demo/lab@1.2.0", "1.2.0", "semver"),
        ("demo/lab@1.2.0-rc.1", "1.2.0-rc.1", "semver"),
        ("registry.test/demo/lab@r3", "r3", "revision_sequence"),
    ],
)
def test_reference_parses_revisions_and_legacy_semver(reference, version, kind) -> None:
    parsed = parse_package_reference(reference)
    assert parsed is not None
    assert parsed.version == version
    assert parsed.version_kind == kind
    assert parsed.is_revision == (kind != "semver")


def test_reference_version_kind_edges() -> None:
    assert reference_version_kind(None) is None
    assert reference_version_kind("deadbee") == "other"  # hex shorter than 8
    assert reference_version_kind("DEADBEEF") == "other"  # hex is lowercase
    assert reference_version_kind("rX") == "other"
    assert not is_revision_ref("1.0.0")
    assert parse_package_reference("demo/lab", allow_missing_version=True).version is None


def test_lockfile_v2_and_v1_parse_to_the_same_shape() -> None:
    v2 = {"lock_version": 2, "entries": [{"lab": "acme/child", "revision": "r4", "sha256": SHA.upper()}]}
    v1 = {
        "lock_version": 1,
        "dependencies": [{"package": "acme/child", "version": "1.0.0", "artifact_sha256": SHA}],
    }
    assert parse_lab_lock(v2, label="lock") == {("acme/child", "r4"): SHA}
    assert parse_lab_lock(v1, label="lock") == {("acme/child", "1.0.0"): SHA}
    assert lab_lock_document({("acme/child", "r4"): SHA}) == {
        "lock_version": 2,
        "entries": [{"lab": "acme/child", "revision": "r4", "sha256": SHA}],
    }


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ({"lock_version": 3, "entries": []}, "lock_version: 2"),
        ({"lock_version": 2}, "entries list"),
        ({"lock_version": 2, "entries": ["x"]}, "invalid lock entry"),
        ({"lock_version": 2, "entries": [{"lab": "a/b", "revision": "r1"}]}, "require lab, revision, sha256"),
        (
            {"lock_version": 2, "entries": [{"lab": "a/b", "revision": "r1", "sha256": SHA}] * 2},
            "duplicate",
        ),
    ],
)
def test_lockfile_rejects_bad_documents(value, message) -> None:
    with pytest.raises(PackageError, match=message):
        parse_lab_lock(value, label="lock")


def _write_parent(path: Path, *, lab: str, revision: str, sha: str) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "lab.yaml").write_text(
        'schema_version: "2.0"\n'
        "title: Parent\nmodels: []\n"
        f"children:\n  - lab: {lab}\n    revision: {revision}\n    alias: child\n"
        "runtime:\n  communication_step: 0.1\n  duration: 0.2\nwiring: []\n",
        encoding="utf-8",
    )
    (path / "biosimulant.lock").write_text(
        f"lock_version: 2\nentries:\n  - lab: {lab}\n    revision: {revision}\n    sha256: {sha}\n",
        encoding="utf-8",
    )
    return path


def test_revision_child_with_lockfile_v2_resolves(tmp_path: Path, monkeypatch) -> None:
    child_package = build_package(_write_child_output_lab(tmp_path / "child"), package_name="acme/child", version="1.0.0")
    child_bytes = child_package.read_bytes()
    child_sha = hashlib.sha256(child_bytes).hexdigest()
    parent = _write_parent(tmp_path / "parent", lab="acme/child", revision="r7", sha=child_sha)
    assert validate_lab_source(parent).valid
    parent_package = build_package(parent)

    class FakeRegistry:
        _v1 = False

        def __init__(self, _base_url=None):
            pass

        def resolve_package(self, package, version):
            assert (package, version) == ("acme/child", "r7")
            return {"id": "rev-1", "package_type": "lab", "sha256": child_sha}

        def download_package(self, artifact_id, *, package_name=None, version=None):
            assert (package_name, version) == ("acme/child", "r7")
            return child_bytes

    monkeypatch.setattr(hub_module, "PublicRegistryClient", FakeRegistry)
    prepared = prepare_lab_package(parent_package, install_deps=False)
    assert prepared.world.module_names == ["child.counter"]


def test_revision_child_requires_a_lock_entry(tmp_path: Path) -> None:
    parent = _write_parent(tmp_path / "parent", lab="acme/child", revision="r7", sha=SHA)
    (parent / "biosimulant.lock").write_text("lock_version: 2\nentries: []\n", encoding="utf-8")
    result = validate_lab_source(parent)
    assert not result.valid
    assert "missing locks for acme/child@r7" in "; ".join(result.errors)


def test_registry_resolves_and_downloads_revisions(monkeypatch) -> None:
    client = PublicRegistryClient("https://registry.test/api/registry/v1", token="t")
    calls: list[tuple[str, str]] = []

    def fake_request(method, url, **kwargs):
        calls.append((method, url))
        if url.endswith("/download"):
            return b"zip-bytes"
        return json.dumps({"id": "rev-1", "sha256": SHA}).encode()

    monkeypatch.setattr(client, "_request_bytes", fake_request)
    artifact = client.resolve_package("demo/lab", "r12")
    assert artifact["package_type"] == "lab"
    assert artifact["revision"] == "r12"
    assert calls[-1] == ("GET", "https://registry.test/api/registry/v1/labs/demo/lab/revisions/r12")
    assert client.download_package("rev-1", package_name="demo/lab", version="deadbeef") == b"zip-bytes"
    assert calls[-1] == (
        "GET",
        "https://registry.test/api/registry/v1/labs/demo/lab/revisions/deadbeef/download",
    )


def test_revision_resolve_falls_back_to_package_route(monkeypatch) -> None:
    client = PublicRegistryClient("https://registry.test/api/registry/v1", token="t")
    calls: list[str] = []

    def fake_request(method, url, **kwargs):
        calls.append(url)
        if "/labs/" in url:
            raise RegistryNotFoundError("missing")
        return b"zip" if url.endswith("/download") else json.dumps({"sha256": SHA}).encode()

    monkeypatch.setattr(client, "_request_bytes", fake_request)
    assert client.resolve_revision("demo/lab", "r3")["sha256"] == SHA
    assert calls[-1].endswith("/packages/demo/lab/r3")
    assert client.download_revision("demo/lab", "r3") == b"zip"
    assert calls[-1].endswith("/packages/demo/lab/r3/download")


def test_push_revision_posts_multipart_bundle(tmp_path: Path, monkeypatch) -> None:
    client = PublicRegistryClient("https://registry.test/api/registry/v1", token="t")
    bundle = tmp_path / "lab.bsilab"
    bundle.write_bytes(b"bundle-bytes")
    seen: dict = {}

    def fake_request(method, url, **kwargs):
        seen.update(method=method, url=url, **kwargs)
        return json.dumps({"id": "rev-9", "sequence": 9, "ref": "demo/lab@r9"}).encode()

    monkeypatch.setattr(client, "_request_bytes", fake_request)
    result = client.push_revision(bundle, lab="demo/lab", message="first save")
    assert result["ref"] == "demo/lab@r9"
    assert seen["method"] == "POST"
    assert seen["url"] == "https://registry.test/api/registry/v1/labs/demo/lab/revisions"
    assert seen["content_type"].startswith("multipart/form-data; boundary=")
    body = seen["body"]
    assert b'name="bundle"; filename="lab.bsilab"' in body
    assert b"bundle-bytes" in body
    assert b'name="message"\r\n\r\nfirst save' in body
    assert seen["headers"]["X-Biosimulant-Sha256"] == hashlib.sha256(b"bundle-bytes").hexdigest()

    with pytest.raises(RegistryError, match="namespace/name"):
        client.push_revision(bundle, lab="demo/lab@r1")
    with pytest.raises(RegistryError, match="labs push"):
        client.publish_package(bundle, package_name="demo/lab", version="1.0.0")
    anonymous = PublicRegistryClient("https://registry.test/api/registry/v1", token="")
    with pytest.raises(RegistryError, match="authentication"):
        anonymous.push_revision(bundle, lab="demo/lab")


@pytest.mark.parametrize(
    "argv",
    [
        ["labs", "publish", "."],
        ["labs", "release", "publish", "manifest.yaml"],
        ["labs", "release", "ci", "manifest.yaml"],
        ["labs", "release", "build", "manifest.yaml"],
        ["packages", "publish", "manifest.yaml"],
        ["packages", "ci", "manifest.yaml"],
    ],
)
def test_canonical_cli_removed_publish_commands_point_at_push(argv, capsys) -> None:
    with pytest.raises(SystemExit) as exc_info:
        canonical_main(["--json", *argv])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    text = captured.out + captured.err
    assert "command_removed" in text
    assert "labs push" in text


def test_canonical_cli_push_dry_run_and_upload(tmp_path: Path, monkeypatch, capsys) -> None:
    lab_dir = _write_lab(tmp_path / "my-lab")

    canonical_main(["--json", "labs", "push", str(lab_dir), "demo/my-lab", "--dry-run"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert payload["data"]["lab"] == "demo/my-lab"
    assert payload["data"]["dryRun"] is True

    pushed: dict = {}

    def fake_push(self, package_file, *, lab, message=None):
        pushed.update(lab=lab, message=message, exists=Path(package_file).is_file())
        return {"id": "rev-2", "sequence": 2, "ref": f"{lab}@r2"}

    monkeypatch.setattr(PublicRegistryClient, "push_revision", fake_push)
    canonical_main(["--json", "labs", "push", str(lab_dir), "demo/my-lab", "-m", "tweak"])
    payload = json.loads(capsys.readouterr().out)
    assert payload["data"]["reference"] == "demo/my-lab@r2"
    assert pushed == {"lab": "demo/my-lab", "message": "tweak", "exists": True}


def test_canonical_cli_push_requires_a_target(tmp_path: Path, capsys) -> None:
    lab_dir = _write_lab(tmp_path / "my-lab")
    with pytest.raises(SystemExit) as exc_info:
        canonical_main(["--json", "labs", "push", str(lab_dir)])
    assert exc_info.value.code == 2
    captured = capsys.readouterr()
    assert "Name the lab" in captured.out + captured.err

    with pytest.raises(SystemExit) as exc_info:
        canonical_main(["--json", "labs", "push", str(lab_dir), "demo/my-lab@r1", "--dry-run"])
    assert exc_info.value.code == 2


def _write_lock_parent(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    (path / "lab.yaml").write_text(
        'schema_version: "2.0"\n'
        "title: Parent\nmodels: []\n"
        "children:\n"
        "  - {alias: hub, lab: acme/child, revision: r7}\n"
        "  - {alias: old, package: acme/old, version: 1.2.0}\n"
        "runtime:\n  communication_step: 0.1\n  duration: 0.2\nwiring: []\n",
        encoding="utf-8",
    )
    return path


class _LockRegistry:
    def __init__(self, *_args, **_kwargs):
        pass

    def resolve_package(self, lab, revision):
        return {"package_type": "lab", "sha256": (SHA if revision == "r7" else "f" * 64).upper()}


def test_lock_lab_writes_v2_lockfile(tmp_path: Path) -> None:
    import yaml

    parent = _write_lock_parent(tmp_path / "parent")
    result = hub_module.lock_lab(parent, client=_LockRegistry())
    written = yaml.safe_load((parent / "biosimulant.lock").read_text(encoding="utf-8"))
    assert written == {
        "lock_version": 2,
        "entries": [
            {"lab": "acme/child", "revision": "r7", "sha256": SHA},
            {"lab": "acme/old", "revision": "1.2.0", "sha256": "f" * 64},
        ],
    }
    assert result["path"] == str(parent / "biosimulant.lock")
    assert parse_lab_lock(written, label="lock")[("acme/child", "r7")] == SHA


def test_lock_lab_rejects_registry_without_sha(tmp_path: Path) -> None:
    class NoSha(_LockRegistry):
        def resolve_package(self, lab, revision):
            return {"package_type": "lab"}

    with pytest.raises(PackageError, match="SHA-256"):
        hub_module.lock_lab(_write_lock_parent(tmp_path / "parent"), client=NoSha())


def test_labs_lock_command(tmp_path: Path, monkeypatch, capsys) -> None:
    parent = _write_lock_parent(tmp_path / "parent")
    monkeypatch.setattr(hub_module, "PublicRegistryClient", _LockRegistry)
    canonical_main(["--json", "labs", "lock", str(parent)])
    payload = json.loads(capsys.readouterr().out)
    assert payload["ok"] is True
    assert (parent / "biosimulant.lock").is_file()


def _write_push_manifest(tmp_path: Path) -> Path:
    _write_lab(tmp_path / "lab-a")
    _write_lab(tmp_path / "lab-b")
    manifest = tmp_path / "biosimulant-packages.yaml"
    manifest.write_text(
        'schema_version: "1"\npackages:\n'
        "  - {package: demo/lab-a, version: 1.0.0, type: lab, path: lab-a}\n"
        "  - {package: demo/lab-b, version: 1.0.0, type: lab, path: lab-b, publish: false}\n",
        encoding="utf-8",
    )
    return manifest


def test_labs_push_manifest_saves_each_lab(tmp_path: Path, monkeypatch, capsys) -> None:
    manifest = _write_push_manifest(tmp_path)
    pushed: list[str] = []

    def fake_push(self, package_file, *, lab, message=None):
        pushed.append(lab)
        return {"ref": f"{lab}@r1"}

    monkeypatch.setattr(PublicRegistryClient, "push_revision", fake_push)
    out = tmp_path / "dist"
    canonical_main(["--json", "labs", "push", "--manifest", str(manifest), "--out", str(out), "-m", "ci"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert pushed == ["demo/lab-a"]
    assert [(item["lab"], item["status"]) for item in data["items"]] == [
        ("demo/lab-a", "saved"),
        ("demo/lab-b", "skipped"),
    ]
    assert data["items"][0]["reference"] == "demo/lab-a@r1"

    canonical_main(["--json", "labs", "push", "--manifest", str(manifest), "--out", str(out), "--dry-run"])
    data = json.loads(capsys.readouterr().out)["data"]
    assert [item["status"] for item in data["items"]] == ["dry-run", "skipped"]


def test_labs_push_manifest_reports_failures(tmp_path: Path, monkeypatch, capsys) -> None:
    manifest = _write_push_manifest(tmp_path)

    def failing_push(self, package_file, *, lab, message=None):
        raise RegistryError("HTTP 500")

    monkeypatch.setattr(PublicRegistryClient, "push_revision", failing_push)
    with pytest.raises(SystemExit) as exc_info:
        canonical_main(["--json", "labs", "push", "--manifest", str(manifest), "--out", str(tmp_path / "dist")])
    assert exc_info.value.code == 1
    captured = capsys.readouterr()
    assert "push_failed" in captured.out + captured.err

    with pytest.raises(SystemExit) as exc_info:
        canonical_main(["--json", "labs", "push", "demo/x", "--manifest", str(manifest)])
    assert exc_info.value.code == 2
