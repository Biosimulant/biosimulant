"""Signal spec and port errors name the module, direction, port and field."""

from __future__ import annotations

import pickle

import pytest

from biosim import (
    ArraySignal,
    BioModule,
    BioWorld,
    ExecutionPolicy,
    SignalSpec,
    SignalSpecError,
    SignalSpecTypeError,
    WiringBuilder,
)
from biosim._errors import PackageError, with_port_context


def _module(*, inputs=None, outputs=None, result=None):
    class Module(BioModule):
        execution_policy = ExecutionPolicy.EACH_WINDOW

        def inputs(self):
            return inputs() if callable(inputs) else dict(inputs or {})

        def outputs(self):
            return outputs() if callable(outputs) else dict(outputs or {})

        def execute(self, inputs, *, context):
            return dict(result or {})

    return Module()


def _add(module, name="docking"):
    world = BioWorld(communication_step=1.0)
    world.add_biomodule(name, module)
    return world


@pytest.mark.parametrize(
    ("spec", "field", "reason"),
    [
        ({"signal_type": "array", "dtype": "float64"}, "shape", "array signal specs require a shape"),
        ({"signal_type": "array", "dtype": "float64", "shape": [-1]}, "shape", "shape dimensions must be non-negative"),
        ({"signal_type": "scalar", "shape": [2]}, "shape", "scalar signal specs cannot declare an array shape"),
        ({"signal_type": "record"}, "schema", "record signal specs require a schema"),
        ({"signal_type": "record", "schema": {"a": "float"}, "shape": [1]}, "shape", "record signal specs cannot declare shape"),
        ({"signal_type": "event", "kind": "state", "interpolation": "none"}, "kind", "event signal specs must declare kind='event'"),
        ({"signal_type": "event", "kind": "event"}, "interpolation", "event signal specs must declare interpolation='none'"),
        ({"signal_type": "scalar", "kind": "event"}, "kind", "non-event signal specs must declare kind='state'"),
        ({"signal_type": "scalar", "dtype": "string", "interpolation": "linear"}, "dtype", "linear interpolation requires a numeric dtype"),
        ({"signal_type": "record", "schema": {"a": "float"}, "interpolation": "linear"}, "interpolation", "linear interpolation is only valid"),
        ({"signal_type": "scalar", "max_age": -1}, "max_age", "max_age must be non-negative"),
        ({"signal_type": "scalar", "accepted_units": ["mM", "mM"]}, "accepted_units", "accepted_units must not contain duplicates"),
        ({"signal_type": "scalar", "value_type": "colour"}, "value_type", "value_type must be one of"),
        ({"signal_type": "scalar", "accepted_profiles": [{"signal_type": "array"}]}, "accepted_profiles[0].shape", "array accepted profiles require a shape"),
        ({"dtype": "float64"}, "signal_type", "signal specs require a signal_type"),
    ],
)
def test_spec_invariants_name_module_direction_port_and_field(spec, field, reason):
    with pytest.raises(SignalSpecError) as excinfo:
        _add(_module(inputs={"receptor": spec}))

    err = excinfo.value
    assert isinstance(err, ValueError)
    assert (err.module, err.direction, err.port, err.field) == ("docking", "input", "receptor", field)
    assert reason in err.reason
    assert str(err).startswith("Module 'docking' input port 'receptor': ")
    assert str(err).endswith(f"(field: {field})")


def test_spec_type_errors_keep_type_error_family():
    with pytest.raises(TypeError) as excinfo:
        _add(_module(inputs={"pose": {"signal_type": "scalar", "accepted_profiles": ["oops"]}}))

    err = excinfo.value
    assert isinstance(err, SignalSpecTypeError)
    assert str(err) == (
        "Module 'docking' input port 'pose': accepted_profiles must contain AcceptedSignalProfile entries "
        "(field: accepted_profiles)"
    )


@pytest.mark.parametrize(
    ("direction", "spec", "field"),
    [
        ("input", SignalSpec.scalar(emitted_unit="mM"), "emitted_unit"),
        ("input", SignalSpec.scalar(accepted_units=["mM"], accepted_profiles=[{"signal_type": "scalar"}]), "accepted_profiles"),
        ("output", SignalSpec.scalar(accepted_units=["mM"]), "accepted_units"),
        ("output", SignalSpec.scalar(accepted_profiles=[{"signal_type": "scalar"}]), "accepted_profiles"),
    ],
)
def test_direction_violation_names_port(direction, spec, field):
    module = _module(**{f"{direction}s": {"ligand": spec}})
    with pytest.raises(SignalSpecError) as excinfo:
        _add(module)

    err = excinfo.value
    assert (err.module, err.direction, err.port, err.field) == ("docking", direction, "ligand", field)
    assert str(err).startswith(f"Module 'docking' {direction} port 'ligand': {direction} SignalSpec declarations")


def test_error_while_building_specs_in_inputs_names_module_and_direction():
    def inputs():
        return {"receptor": SignalSpec.array(dtype="float64", shape=None)}

    with pytest.raises(ValueError) as excinfo:
        _add(_module(inputs=inputs))

    err = excinfo.value
    assert isinstance(err, SignalSpecError)
    assert (err.module, err.direction, err.port, err.field) == ("docking", "input", None, "shape")
    assert str(err) == "Module 'docking' input ports: array signal specs require a shape (field: shape)"


def test_plain_error_raised_by_outputs_is_wrapped_and_chained():
    def outputs():
        return {"pose": SignalSpec.scalar(dtyp="float64")}  # typo raises a plain TypeError

    with pytest.raises(SignalSpecTypeError) as excinfo:
        _add(_module(outputs=outputs))

    err = excinfo.value
    assert str(err).startswith("Module 'docking' output ports: ")
    assert "dtyp" in str(err)
    assert type(err.__cause__) is TypeError


def test_unrelated_errors_from_inputs_pass_through():
    def inputs():
        raise RuntimeError("database offline")

    with pytest.raises(RuntimeError, match="^database offline$"):
        _add(_module(inputs=inputs))


def test_existing_module_messages_are_not_prefixed_twice():
    with pytest.raises(TypeError) as excinfo:
        _add(_module(inputs=lambda: ["not", "a", "mapping"]))
    assert str(excinfo.value).count("Module 'docking'") == 1
    assert not isinstance(excinfo.value, SignalSpecTypeError)

    def inputs():
        raise ValueError("Module 'docking' already explains itself")

    with pytest.raises(ValueError) as excinfo:
        _add(_module(inputs=inputs))
    assert str(excinfo.value) == "Module 'docking' already explains itself"


def test_wiring_path_names_module_and_port():
    world = BioWorld(communication_step=1.0)
    builder = WiringBuilder(world)
    builder.add("source", _module(outputs={"pose": SignalSpec.scalar()}))
    # Register without BioWorld so WiringBuilder.apply does the port checks.
    builder.registry["docking"] = _module(inputs={"receptor": {"signal_type": "record"}})

    with pytest.raises(SignalSpecError) as excinfo:
        builder.connect("source.pose", ["docking.receptor"]).apply()

    assert str(excinfo.value) == (
        "Module 'docking' input port 'receptor': record signal specs require a schema (field: schema)"
    )


def test_wiring_path_names_module_when_inputs_raises():
    world = BioWorld(communication_step=1.0)
    builder = WiringBuilder(world)
    builder.add("source", _module(outputs={"pose": SignalSpec.scalar()}))

    def inputs():
        return {"receptor": SignalSpec.scalar(max_age=-1.0)}

    builder.registry["docking"] = _module(inputs=inputs)
    with pytest.raises(SignalSpecError, match="^Module 'docking' input ports: max_age must be non-negative"):
        builder.connect("source.pose", ["docking.receptor"]).apply()


def test_runtime_value_mismatch_names_module_port_and_signal():
    spec = SignalSpec.array(dtype="float64", shape=(3,))
    world = _add(_module(outputs={"pose": spec}, result={"pose": [1.0, 2.0]}))

    with pytest.raises(SignalSpecError) as excinfo:
        world.run(duration=1.0)

    err = excinfo.value
    assert (err.module, err.direction, err.port, err.signal, err.field) == ("docking", "output", "pose", "pose", "shape")
    assert str(err) == (
        "Module 'docking' output port 'pose': array signal shape (2,) != declared shape (3,) (field: shape)"
    )


def test_standalone_signal_value_errors_name_the_signal():
    spec = SignalSpec.array(dtype="float64", shape=(3,))
    with pytest.raises(ValueError, match=r"^Signal 'pose': array signal shape \(2,\) != declared shape \(3,\)"):
        ArraySignal(source="docking", name="pose", value=[1.0, 2.0], emitted_at=0.0, spec=spec)


def test_with_port_context_rules():
    plain = ValueError("bad shape")
    wrapped = with_port_context(plain, module="m", direction="input", port="p", field="shape")
    assert isinstance(wrapped, SignalSpecError)
    assert wrapped.__cause__ is plain
    assert str(wrapped) == "Module 'm' input port 'p': bad shape (field: shape)"

    existing = SignalSpecError("reason", module="inner", field="dtype")
    assert with_port_context(existing, module="outer", direction="output", port="q") is existing
    assert (existing.module, existing.direction, existing.port, existing.field) == ("inner", "output", "q", "dtype")

    package_error = PackageError("package problem")
    assert with_port_context(package_error, module="m") is package_error
    key_error = KeyError("x")
    assert with_port_context(key_error, module="m") is key_error


def test_signal_spec_errors_pickle_with_context():
    err = SignalSpecError("reason", module="m", direction="input", port="p", field="shape")
    restored = pickle.loads(pickle.dumps(err))
    assert type(restored) is SignalSpecError
    assert str(restored) == str(err)
    assert restored.port == "p"


def test_direct_spec_construction_still_raises_value_error_with_reason():
    with pytest.raises(ValueError, match="array signal specs require a shape"):
        SignalSpec(signal_type="array")
