"""Text arrays must survive the same post-inference path as numeric output."""

import numpy as np
import pytest

from biosim import BioModule, BioWorld, ExecutionPolicy, SignalSpec
from biosim.signals import ArraySignal


@pytest.mark.parametrize("values", [[], ["TP53", "a much longer gene name", "β-catenin"]])
def test_string_array_round_trip_preserves_values_and_contract(values):
    spec = SignalSpec.array(dtype="string", shape=(len(values),))
    signal = ArraySignal("model", "genes", values, 0, spec=spec)
    restored = ArraySignal.from_wire_dict(signal.to_dict(), spec=spec)
    assert restored.value.tolist() == values
    assert restored.value.dtype.kind == "U"
    assert restored.spec.dtype == "string"
    assert restored.spec.to_dict() == spec.to_dict()


def test_once_module_can_complete_inference_with_text_and_numeric_arrays():
    class Prediction(BioModule):
        execution_policy = ExecutionPolicy.ONCE_BEFORE_RUN

        def outputs(self):
            return {
                "genes": SignalSpec.array(dtype="string", shape=(2,)),
                "expression": SignalSpec.array(dtype="float32", shape=(2,)),
            }

        def execute(self, inputs, *, context):
            return {"genes": ["TP53", "BRCA1"], "expression": [1.5, 2.5]}

    world = BioWorld(communication_step=1)
    world.add_biomodule("prediction", Prediction())
    world.run(duration=1)
    outputs = world.get_outputs("prediction")
    assert outputs["genes"].value.tolist() == ["TP53", "BRCA1"]
    np.testing.assert_array_equal(outputs["expression"].value, [1.5, 2.5])
    assert outputs["expression"].value.dtype == np.dtype("float32")
