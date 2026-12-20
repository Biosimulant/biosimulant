"""Tests for biosim.__main__ (CLI) – achieve 100% coverage."""
import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest

from biosim.__main__ import load_config, create_world, run_headless, main
from tests.test_pack import _write_lab_release_identity


class TestLoadConfig:
    def test_yaml(self, tmp_path):
        p = tmp_path / "cfg.yaml"
        p.write_text("runtime:\n  communication_step: 0.1\nmodules:\n  eye:\n    class: examples.wiring_builder_demo.Eye\n")
        result = load_config(p)
        assert "modules" in result

    def test_yml(self, tmp_path):
        p = tmp_path / "cfg.yml"
        p.write_text("version: '1'\n")
        result = load_config(p)
        assert result["version"] == "1"

    def test_yaml_empty(self, tmp_path):
        p = tmp_path / "cfg.yaml"
        p.write_text("")
        result = load_config(p)
        assert result == {}

    def test_toml(self, tmp_path):
        p = tmp_path / "cfg.toml"
        p.write_text('[meta]\ntitle = "test"\n')
        result = load_config(p)
        assert result["meta"]["title"] == "test"

    def test_tml(self, tmp_path):
        p = tmp_path / "cfg.tml"
        p.write_text('[meta]\ntitle = "test"\n')
        result = load_config(p)
        assert result["meta"]["title"] == "test"

    def test_unsupported_format(self, tmp_path):
        p = tmp_path / "cfg.json"
        p.write_text("{}")
        with pytest.raises(SystemExit):
            load_config(p)

    def test_yaml_import_error(self, tmp_path):
        """yaml ImportError should print error and sys.exit(1)."""
        p = tmp_path / "cfg.yaml"
        p.write_text("x: 1\n")
        import builtins
        real_import = builtins.__import__
        def fake_import(name, *args, **kwargs):
            if name == "yaml":
                raise ImportError("No module named 'yaml'")
            return real_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=fake_import):
            with pytest.raises(SystemExit) as exc_info:
                load_config(p)
            assert exc_info.value.code == 1

    def test_toml_all_imports_fail(self, tmp_path):
        """toml ImportError should print error and sys.exit(1)."""
        p = tmp_path / "cfg.toml"
        p.write_text('[meta]\ntitle = "test"\n')
        import builtins
        real_import = builtins.__import__
        def fake_import(name, *args, **kwargs):
            if name in ("tomllib", "tomli"):
                raise ImportError(f"No module named '{name}'")
            return real_import(name, *args, **kwargs)
        with patch("builtins.__import__", side_effect=fake_import):
            with pytest.raises(SystemExit) as exc_info:
                load_config(p)
            assert exc_info.value.code == 1

    def test_toml_tomli_fallback(self, tmp_path):
        """When tomllib fails but tomli succeeds."""
        p = tmp_path / "cfg.toml"
        p.write_text('[meta]\ntitle = "test"\n')
        import builtins
        real_import = builtins.__import__
        def fake_import(name, *args, **kwargs):
            if name == "tomllib":
                raise ImportError("No module named 'tomllib'")
            return real_import(name, *args, **kwargs)
        # Only test if tomli is available
        try:
            import tomli
        except ImportError:
            pytest.skip("tomli not available")
        with patch("builtins.__import__", side_effect=fake_import):
            result = load_config(p)
        assert result["meta"]["title"] == "test"


class TestCreateWorld:
    def test_creates_bioworld(self):
        world = create_world({"runtime": {"communication_step": 0.1}})
        from biosim.world import BioWorld
        assert isinstance(world, BioWorld)


class TestRunHeadless:
    def test_basic_run(self, biosim, capsys):
        world = biosim.BioWorld(communication_step=0.1)

        class M(biosim.BioModule):
            def __init__(self):
                pass

            def advance_window(self, _start, t):
                pass

            def get_outputs(self):
                return {}

        world.add_biomodule("m", M())
        run_headless(world, duration=0.2)
        captured = capsys.readouterr()
        assert "Running simulation" in captured.out
        assert "Simulation complete" in captured.out
        assert "No visuals collected" in captured.out

    def test_with_visuals(self, biosim, capsys):
        world = biosim.BioWorld(communication_step=0.1)

        class VisModule(biosim.BioModule):
            def __init__(self):
                pass

            def advance_window(self, _start, t):
                pass

            def get_outputs(self):
                return {}

            def visualize(self):
                return {"render": "bar", "data": {"items": [{"label": "a", "value": 1}]}}

        world.add_biomodule("vis", VisModule())
        run_headless(world, duration=0.1)
        captured = capsys.readouterr()
        assert "Collected visuals" in captured.out
        assert "vis" in captured.out
        assert "bar" in captured.out


class TestMain:
    def test_missing_config(self, tmp_path):
        with patch("sys.argv", ["biosim", str(tmp_path / "nonexistent.yaml")]):
            with pytest.raises(SystemExit):
                main()

    def test_headless_run(self, tmp_path):
        from examples.wiring_builder_demo import Eye, LGN

        cfg = tmp_path / "wiring.yaml"
        cfg.write_text(f"""
modules:
  eye:
    class: "{Eye.__module__}.{Eye.__name__}"
  lgn:
    class: "{LGN.__module__}.{LGN.__name__}"
runtime:
  communication_step: 0.1
wiring:
  - from: "eye.visual_stream"
    to: ["lgn.retina"]
""")
        with patch("sys.argv", ["biosim", str(cfg), "--duration", "0.2"]):
            main()

    def test_headless_run_without_tick_arg(self, tmp_path):
        from examples.wiring_builder_demo import Eye

        cfg = tmp_path / "wiring.yaml"
        cfg.write_text(f"""
modules:
  eye:
    class: "{Eye.__module__}.{Eye.__name__}"
runtime:
  communication_step: 0.1
""")
        with patch("sys.argv", ["biosim", str(cfg), "--duration", "0.1"]):
            main()

    def test_simui_flag_removed(self, tmp_path):
        """The old top-level --simui flag should no longer be accepted."""
        from examples.wiring_builder_demo import Eye

        cfg = tmp_path / "wiring.yaml"
        cfg.write_text(f"""
modules:
  eye:
    class: "{Eye.__module__}.{Eye.__name__}"
runtime:
  communication_step: 0.1
""")
        with patch("sys.argv", ["biosim", str(cfg), "--simui"]):
            with pytest.raises(SystemExit) as exc_info:
                main()
        assert exc_info.value.code == 2

    def test_module_count_exception(self, tmp_path):
        """If module_names raises, module_count should default to 0."""
        from examples.wiring_builder_demo import Eye

        cfg = tmp_path / "wiring.yaml"
        cfg.write_text(f"""
modules:
  eye:
    class: "{Eye.__module__}.{Eye.__name__}"
runtime:
  communication_step: 0.1
""")
        with patch("sys.argv", ["biosim", str(cfg), "--duration", "0.1"]):
            with patch("biosim.world.BioWorld.module_names", new_callable=lambda: property(lambda self: (_ for _ in ()).throw(RuntimeError("test")))):
                main()

    def test_labs_package_human_output(self, tmp_path, capsys):
        lab_dir = tmp_path / "lab"
        with patch("sys.argv", ["biosim", "labs", "init", str(lab_dir), "--name", "CLI Lab"]):
            main()
        capsys.readouterr()
        _write_lab_release_identity(lab_dir, "local/cli-lab", "1.0.0")

        with patch(
            "sys.argv",
            [
                "biosim",
                "labs",
                "package",
                str(lab_dir),
                "--out",
                str(tmp_path / "dist"),
                "--package",
                "local/cli-lab",
                "--version",
                "1.0.0",
            ],
        ):
            main()

        captured = capsys.readouterr()
        assert "Biosimulant lab package built." in captured.out
        assert "local/cli-lab@1.0.0" in captured.out

    def test_labs_validate_archive_failure_human_output(self, tmp_path, capsys):
        package_path = tmp_path / "bad.bsilab"
        package_path.write_bytes(b"not a zip")

        with patch("sys.argv", ["biosim", "labs", "validate", str(package_path)]):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 1
        captured = capsys.readouterr()
        assert "Biosimulant package validation failed." in captured.err
        assert "not a zip" in captured.err.lower() or "file is not a zip file" in captured.err.lower()

    def test_packages_build_human_output(self, tmp_path, capsys):
        lab_dir = tmp_path / "pkg-lab"
        with patch("sys.argv", ["biosim", "labs", "init", str(lab_dir), "--name", "Pkg Lab"]):
            main()
        capsys.readouterr()
        _write_lab_release_identity(lab_dir, "declared/lab", "9.9.9")

        manifest = tmp_path / "biosimulant-packages.yaml"
        manifest.write_text(
            """
schema_version: 1
packages:
  - package: declared/lab
    version: 9.9.9
    type: lab
    path: pkg-lab
""".strip()
            + "\n",
            encoding="utf-8",
        )

        from biosim.__main__ import _main_packages

        _main_packages(["build", str(manifest), "--out", str(tmp_path / "dist")])

        captured = capsys.readouterr()
        assert "Biosimulant package manifest build succeeded." in captured.out
        assert "declared/lab@9.9.9" in captured.out

    def test_removed_pack_command_error_output(self, capsys):
        with patch("sys.argv", ["biosim", "pack", "fetch", "badref"]):
            with pytest.raises(SystemExit) as exc_info:
                main()

        assert exc_info.value.code == 2
        captured = capsys.readouterr()
        assert "Command removed: biosimulant pack" in captured.err
        assert "biosimulant labs package" in captured.err
