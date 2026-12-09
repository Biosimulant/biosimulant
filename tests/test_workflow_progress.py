import io
import json

import pytest

from biosim.progress import ProgressReporter


def test_primary_namespace_shares_the_same_reporter():
    from biosimulant.progress import ProgressReporter as PublicReporter

    assert PublicReporter is ProgressReporter


def test_progress_is_opt_in_and_throttled_but_transitions_flush(monkeypatch):
    stream = io.StringIO()
    now = [0.0]
    reporter = ProgressReporter(stream=stream, clock=lambda: now[0])
    monkeypatch.delenv("BIOSIM_PROGRESS_EVENTS", raising=False)
    assert reporter.report("quantification", completed=0, total=10) is False
    monkeypatch.setenv("BIOSIM_PROGRESS_EVENTS", "1")
    assert reporter.report("quantification", state="started", completed=0, total=10)
    assert reporter.report("quantification", completed=1, total=10) is False
    now[0] = 5
    assert reporter.report("quantification", completed=2, total=10, unit="samples")
    assert reporter.report(
        "quantification", state="checkpoint", checkpoint_ref="sample-2"
    )
    assert reporter.report("quantification", state="completed", completed=10, total=10)
    assert reporter.report("analysis", completed=0, total=2)
    events = [
        json.loads(line.removeprefix("BSIM_PROGRESS: "))["workflow"]
        for line in stream.getvalue().splitlines()
    ]
    assert [event["sequence"] for event in events] == [1, 2, 3, 4, 5]
    assert len({event["emitter_id"] for event in events}) == 1
    assert events[1]["completed"] == 2 and events[1]["unit"] == "samples"


@pytest.mark.parametrize(
    "kwargs",
    [
        {"completed": -1},
        {"completed": True},
        {"completed": 5, "total": 4},
        {"total": 0},
        {"message": "x\ny"},
        {"state": []},
        {"completed": float("nan")},
    ],
)
def test_invalid_values_never_emit(kwargs):
    stream = io.StringIO()
    with pytest.raises(ValueError):
        ProgressReporter(stream=stream, enabled=True).report("alignment", **kwargs)
    assert stream.getvalue() == ""
