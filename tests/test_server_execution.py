from __future__ import annotations

import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

from biosim import __main__ as cli
from biosim.pack import PackageError, build_package
from biosim.server_execution import normalize_local_files, preflight, prepare_environment
from biosim.server_kit import write_server_kit
from tests.test_cli_output_lifetime import _lab_with_file_output


def file_lab(tmp_path):
    lab = _lab_with_file_output(tmp_path / "lab")
    model = lab / "models/counter/src/counter.py"
    text = model.read_text().replace("step: float = 1.0", "step: float = 1.0, input_file: str = ''")
    text = text.replace("self.step = step", "self.step = float(Path(input_file).read_text()) if input_file else step")
    model.write_text(text)
    package = build_package(lab, output_path=tmp_path / "lab.bsilab", package_name="local/files", version="1.0.0")
    return lab, package


def test_explicit_paths_resolve_against_input_file_without_rewriting_other_strings(tmp_path):
    data = tmp_path / "input file.txt"
    data.write_text("4")
    manifest = {"models": [{"alias": "counter"}], "io": {"inputs": [{"name": "data", "maps_to": "counter.data"}]}}
    result, files = normalize_local_files(manifest, {"local_files": {"data": data.name}, "parameters": {"label": "relative/string"}}, tmp_path)
    assert result["simulation_config"]["runtime"]["initial_inputs"]["data"] == str(data)
    assert result["parameters"]["label"] == "relative/string"
    assert files[0]["size_bytes"] == 1
    with pytest.raises(PackageError, match="Unknown local file"):
        normalize_local_files(manifest, {"local_files": {"guessed": data.name}}, tmp_path)
    with pytest.raises(PackageError, match="both as a value"):
        normalize_local_files(manifest, {"local_files": {"data": data.name},
            "simulation_config": {"initial_inputs": {"counter": {"data": "duplicate"}}}}, tmp_path)


@pytest.mark.parametrize("value", [None, [], "not an object"])
def test_malformed_local_file_bindings_fail_cleanly(tmp_path, value):
    with pytest.raises(PackageError, match="local_files"):
        normalize_local_files({}, {"local_files": value}, tmp_path)


def test_prepare_refuses_prefix_inside_lab_before_creating_it(tmp_path):
    lab, _ = file_lab(tmp_path)
    with pytest.raises(PackageError, match="outside"):
        prepare_environment(lab, lab / "environment")
    assert not (lab / "environment").exists()


def test_public_cli_exposes_commands_and_failure_details(tmp_path, capsys):
    from biosimulant.__main__ import main
    _, package = file_lab(tmp_path)
    main(["commands", "list", "--json"])
    commands = json.loads(capsys.readouterr().out)["data"]["commands"]
    assert {"labs preflight", "labs prepare", "labs server-kit"} <= {c["path"] for c in commands}
    with pytest.raises(SystemExit):
        main(["labs", "preflight", str(package), "--expected-sha256", "0" * 64, "--json"])
    envelope = json.loads(capsys.readouterr().out)
    assert not envelope["ok"]
    assert "SHA-256" in json.dumps(envelope["error"])


def test_preflight_never_imports_model_or_executes_setup(tmp_path):
    lab, _ = file_lab(tmp_path)
    marker = tmp_path / "executed"
    model = lab / "models/counter/src/counter.py"
    model.write_text(f"raise RuntimeError('must not import during inspection')\n" + model.read_text())
    path = lab / "lab.yaml"
    document = yaml.safe_load(path.read_text())
    document["runtime"]["setup"] = {"command": ["python", "-c", f"open({str(marker)!r},'w').write('bad')"]}
    path.write_text(yaml.safe_dump(document))
    assert preflight(lab)["ready"]
    assert not marker.exists()


def test_preflight_missing_input_and_unsupported_environment(tmp_path):
    lab, package = file_lab(tmp_path)
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({"local_files": {"parameters.counter.input_file": "absent"}}))
    assert not preflight(package, inputs_file=inputs)["ready"]
    assert not preflight(package, expected_sha256="0" * 64)["ready"]
    document = yaml.safe_load((lab / "lab.yaml").read_text())
    document["runtime"]["environment"] = {"base": "example@sha256:" + "a" * 64}
    (lab / "lab.yaml").write_text(yaml.safe_dump(document))
    blocked = preflight(lab)
    assert not blocked["ready"]
    assert "hosted" in blocked["blockers"][0]["message"]


def test_real_cli_reads_external_file_and_keeps_model_relative_output(tmp_path):
    _, package = file_lab(tmp_path)
    data = tmp_path / "data with spaces.txt"
    data.write_text("4")
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({"local_files": {"parameters.counter.input_file": data.name}}))
    run = tmp_path / "run"
    cli._main_labs(["run", str(package), "--run-input-file", str(inputs), "--run-dir", str(run), "--no-install-deps", "--json"])
    results = json.loads((run / "results.json").read_text())
    assert (results["package"], results["version"]) == ("local/files", "1.0.0")
    output = Path(results["outputs"]["counter"]["files"]["value"]["report_file"])
    assert output.is_file()
    assert output.read_text() == "count\n8.0\n"
    assert data.read_text() == "4"
    assert json.loads((run / "run-status.json").read_text())["status"] == "completed"
    assert json.loads((run / "run-status.json").read_text())["execution_outcome"]["state"] == "completed"
    assert json.loads((run / "output-manifest.json").read_text())["files"][0]["sha256"]
    with pytest.raises(SystemExit):
        cli._main_labs(["run", str(package), "--run-dir", str(run), "--no-install-deps"])
    assert output.is_file()


def test_bad_input_writes_terminal_failure_without_overwriting_previous_run(tmp_path):
    _, package = file_lab(tmp_path)
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({"local_files": {"parameters.counter.input_file": "missing"}}))
    run = tmp_path / "failed"
    with pytest.raises(SystemExit):
        cli._main_labs(["run", str(package), "--run-dir", str(run), "--run-input-file", str(inputs), "--no-install-deps"])
    assert json.loads((run / "run-status.json").read_text())["status"] == "failed"


def test_kit_is_atomic_checksum_pinned_and_does_not_include_data(tmp_path):
    _, package = file_lab(tmp_path)
    data = tmp_path / "private.bin"
    data.write_bytes(b"do not export")
    kit = tmp_path / "kit with spaces"
    result = write_server_kit(package, kit)
    assert (kit / "lab.bsilab").read_bytes() == package.read_bytes()
    assert result["package_sha256"] in (kit / "package.sha256").read_text()
    assert not (kit / data.name).exists()
    assert '--prepared-environment' in (kit / "run.sh").read_text()
    assert 'exec bash "$1/run.sh"' in (kit / "job.slurm").read_text()
    for name in ["run.sh", "job.slurm"]:
        subprocess.run(["bash", "-n", str(kit / name)], check=True)
    relative = subprocess.run(["bash", str(kit / "run.sh"), "relative.json", "run"], capture_output=True, text=True)
    assert relative.returncode == 2
    assert "absolute paths" in relative.stderr
    with pytest.raises(PackageError):
        write_server_kit(package, kit)


@pytest.mark.integration
def test_prepared_environment_real_child_reuse_and_drift(tmp_path):
    lab, package = file_lab(tmp_path)
    environment = tmp_path / "environment"
    first = prepare_environment(package, environment)
    assert not first["reused"]
    assert prepare_environment(package, environment)["reused"]
    assert preflight(package, prepared_environment=environment)["ready"]
    kit = tmp_path / "kit with spaces"
    write_server_kit(package, kit)
    data = tmp_path / "external data.txt"
    data.write_text("4")
    inputs = tmp_path / "inputs.json"
    inputs.write_text(json.dumps({"local_files": {"parameters.counter.input_file": data.name}}))
    run = tmp_path / "prepared-run"
    env = {**os.environ, "PATH": str(environment / ("Scripts" if os.name == "nt" else "bin")) + os.pathsep + os.environ["PATH"],
           "BIOSIM_SERVER_ENVIRONMENT": str(environment), "UV_OFFLINE": "1"}
    child = subprocess.run(["bash", str(kit / "run.sh"), str(inputs), str(run)], env=env, capture_output=True, text=True, timeout=60)
    assert child.returncode == 0, child.stdout + child.stderr
    result = json.loads((run / "results.json").read_text())
    assert result["package"] == "local/files"
    assert Path(result["outputs"]["counter"]["files"]["value"]["report_file"]).read_text() == "count\n8.0\n"
    if os.name != "nt":
        # A real scheduler-style SIGTERM reaches the CLI while it waits on a
        # separate model process group. Neither the child nor a running status
        # may survive cancellation.
        marker = tmp_path / "child.pid"
        model = lab / "models/counter/src/counter.py"
        model.write_text(model.read_text().replace("self.value += self.step",
            f"import os,time\n        Path({str(marker)!r}).write_text(str(os.getpid()))\n        time.sleep(60)\n        self.value += self.step"))
        slow = build_package(lab, output_path=tmp_path / "slow.bsilab", package_name="local/slow", version="1.0.0")
        cancelled = tmp_path / "cancelled-run"
        process = subprocess.Popen([str(environment / "bin/biosimulant"), "labs", "run", str(slow),
                                    "--prepared-environment", str(environment), "--run-dir", str(cancelled), "--json"],
                                   env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            deadline = time.monotonic() + 15
            while not marker.exists() and process.poll() is None and time.monotonic() < deadline:
                time.sleep(0.05)
            assert marker.exists(), process.communicate(timeout=5)
            child_pid = int(marker.read_text())
            process.terminate()
            process.communicate(timeout=15)
            assert process.returncode == 130
            assert json.loads((cancelled / "run-status.json").read_text())["status"] == "cancelled"
            with pytest.raises(ProcessLookupError):
                os.kill(child_pid, 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.communicate(timeout=5)
    receipt = environment / "server-environment.json"
    record = json.loads(receipt.read_text())
    record["installed"]["packages"].append(["forged", "1.0"])
    receipt.write_text(json.dumps(record))
    assert not preflight(package, prepared_environment=environment)["ready"]


def test_run_directory_inventories_undeclared_files_and_restores_cwd(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from biosim.server_kit import execution_directory, finish_run_directory

    original = Path.cwd()
    monkeypatch.setenv("BSIM_OUTPUT_DIR", "prior")
    root = tmp_path / "run"
    root.mkdir()
    args = SimpleNamespace(_server_run_started=root)
    with execution_directory(args):
        path = Path(os.environ["BSIM_OUTPUT_DIR"]) / "nested"
        path.mkdir(parents=True)
        Path("outputs/nested/x.csv").write_text("x")
        Path("outputs/link.csv").symlink_to(tmp_path / "private.csv")
    assert Path.cwd() == original
    assert os.environ["BSIM_OUTPUT_DIR"] == "prior"
    finish_run_directory(args, error="partial run")
    manifest = json.loads((root / "output-manifest.json").read_text())
    assert [item["relative_path"] for item in manifest["files"]] == ["outputs/nested/x.csv"]
    assert manifest["skipped"] == [{"reason": "invalid_path"}]
