# Workflow progress

Long-running models can report their current stage without keeping an agent
active. In an instrumented managed run, events are stored against the existing
run ID and shown in Studio and Desktop. This helper is available in SDK builds
that contain `biosim.progress`; older installed SDK versions must be upgraded
before importing it.

```python
from biosimulant.progress import report_progress

report_progress("alignment", state="started", completed=0, total=len(samples) or None, unit="samples")
for index, sample in enumerate(samples, start=1):
    align(sample)
    report_progress("alignment", completed=index, total=len(samples) or None, unit="samples")
report_progress("alignment", state="completed", completed=len(samples), total=len(samples) or None, unit="samples")
```

Omit `total` when it is unknown. A supplied total must be positive, so an empty
workload should report `completed=0` without a total. Stage identifiers contain
letters, numbers, `_`, `.`, `:`, `/` or `-`, up to 128 characters. Keep a stage's
counters nondecreasing within one reporter attempt. Create a new reporter for
an independently restarted attempt; its emitter ID separates its event sequence.

Set `BIOSIM_PROGRESS_EVENTS=1` to enable emission. Managed workspace commands
already enable this setting. Ordinary updates are throttled to five seconds;
stage changes and `started`, `completed`, `failed` and `checkpoint` events flush
immediately. The default reporter writes newline-delimited events to stderr.
Tests or custom runtimes can construct `ProgressReporter(stream=..., enabled=True)`.

```python
# Save first, then report the logical checkpoint reference.
save_checkpoint()
report_progress("alignment", state="checkpoint", checkpoint_ref="aligned-sample-3")
```

The checkpoint reference is telemetry, not a file upload or a retention guarantee.
Messages are limited to 512 characters, units to 64 and checkpoint references to
255. Do not put secrets, private input data or signed URLs in these fields.

The wire format is `BSIM_PROGRESS: {"workflow": {...}}` with `schema_version=1`,
`stage_id`, `stage_state`, `emitter_id` and a monotonically increasing `sequence`.
Optional fields are `completed`, `total`, `unit`, `message`, and `checkpoint_ref`.
Counts must be nonnegative integers no larger than 2**53 - 1. The receiver ignores
malformed events and replays, and bounds the number of emitters. Existing
simulation progress events continue to work.

Counts and percentages describe the current stage only. These events cannot
change execution status, provider identity or billing. The compute provider and
executor establish completion, failure, timeout and cancellation. A reported
stage failure or success is not a scientific validation result.
