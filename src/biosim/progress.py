"""Report workflow stage progress without keeping a host agent active.

Use ``from biosim.progress import report_progress`` inside long-running model
code. Emission is opt-in through BIOSIM_PROGRESS_EVENTS, like simulation progress.
Counters describe work units, never a claim of scientific validity or run success.
"""

from __future__ import annotations

import json
import os
import re
import sys
import threading
import time
from typing import TextIO
from uuid import uuid4

_ID = re.compile(r"^[A-Za-z0-9_.:/-]{1,128}$")


class ProgressReporter:
    def __init__(
        self,
        *,
        stream: TextIO | None = None,
        clock=time.monotonic,
        min_interval: float = 5.0,
        enabled: bool | None = None,
    ):
        self.stream, self.clock, self.min_interval = (
            stream,
            clock,
            max(0.0, min_interval),
        )
        self.enabled = enabled
        self.emitter_id, self.sequence = str(uuid4()), 0
        self._last_stage = None
        self._last_at = float("-inf")
        self._lock = threading.Lock()

    def report(
        self,
        stage: str,
        *,
        completed: int | None = None,
        total: int | None = None,
        unit: str | None = None,
        message: str | None = None,
        state: str = "running",
        checkpoint_ref: str | None = None,
    ) -> bool:
        if not isinstance(stage, str) or not _ID.fullmatch(stage):
            raise ValueError(
                "stage must be a stable identifier of up to 128 characters"
            )
        if not isinstance(state, str) or state not in {
            "started",
            "running",
            "completed",
            "failed",
            "checkpoint",
        }:
            raise ValueError("Unsupported progress state")
        for count in (completed, total):
            if count is not None and (
                type(count) is not int or not 0 <= count <= 2**53 - 1
            ):
                raise ValueError("Progress counts must be nonnegative integers")
        if total is not None and (total == 0 or (completed or 0) > total):
            raise ValueError("Progress must not exceed a positive total")
        for text, limit in ((unit, 64), (message, 512), (checkpoint_ref, 255)):
            if text is not None and (
                not isinstance(text, str)
                or len(text) > limit
                or any(ord(c) < 32 for c in text)
            ):
                raise ValueError("Invalid progress text")
        enabled = (
            self.enabled
            if self.enabled is not None
            else os.environ.get("BIOSIM_PROGRESS_EVENTS", "").strip().lower()
            in {"1", "true", "yes"}
        )
        if not enabled:
            return False
        with self._lock:
            now = self.clock()
            if (
                state == "running"
                and stage == self._last_stage
                and now - self._last_at < self.min_interval
            ):
                return False
            self.sequence += 1
            workflow = {
                "schema_version": 1,
                "stage_id": stage,
                "stage_state": state,
                "emitter_id": self.emitter_id,
                "sequence": self.sequence,
            }
            workflow.update(
                {
                    k: v
                    for k, v in {
                        "completed": completed,
                        "total": total,
                        "unit": unit,
                        "message": message,
                        "checkpoint_ref": checkpoint_ref,
                    }.items()
                    if v is not None
                }
            )
            target = self.stream if self.stream is not None else sys.stderr
            target.write(
                "BSIM_PROGRESS: "
                + json.dumps({"workflow": workflow}, allow_nan=False)
                + "\n"
            )
            target.flush()
            self._last_at, self._last_stage = now, stage
            return True


_reporter = ProgressReporter()


def report_progress(stage: str, **kwargs) -> bool:
    """Emit bounded, throttled progress; starts/finishes/checkpoints flush immediately."""
    return _reporter.report(stage, **kwargs)
