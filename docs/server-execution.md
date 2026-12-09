# Packaged Labs on servers and HPC

Version 0.0.45 adds three explicit local commands:

```
biosimulant labs server-kit lab.bsilab --output kit --expected-sha256 SHA256
biosimulant labs preflight kit/lab.bsilab --run-input-file inputs.json --json
biosimulant labs prepare kit/lab.bsilab --environment kit/environment --json
bash kit/run.sh /absolute/inputs.json /absolute/new-run-directory
```

`server-kit` retains the exact downloaded package and checksum, generates the
Lab's input template and Linux/Slurm wrappers, and refuses an existing destination.
For a source directory, it builds a source-only package; keep datasets elsewhere.
Vendor package-backed children before exporting an offline kit.

`local_files` in a run-input JSON is an explicit map from a public input name or
`parameters.MODEL.PARAMETER` to a path string or `{path, kind}` object. Kind is
`file` by default or `directory`. Relative paths resolve beside the JSON file.
Ordinary parameter strings are not rewritten. Missing and conflicting bindings
fail before execution. Local files are never uploaded by these commands.

Preflight does not import model code, install packages or execute setup. It checks
effective resources (including affinity, common cgroups and Slurm hints), paths,
software declarations and optional expected package SHA-256. Pass
`--prepared-environment` to validate a ready prefix; without it, software execution
remains unverified. Driver-visible GPU hardware is not a framework execution test.
Numeric and GPU UUID visibility masks are respected; unverified MIG allocations
are refused instead of claiming the full physical GPU's resources.

Preparation executes setup and installs exact dependencies into a new prefix.
Its ready receipt binds software/setup identity, platform, interpreter package
inventory and prefix location. A repeated matching prepare reuses it; drift,
interruption or a mismatched Lab refuses reuse. Do not move the prefix. Preparation
can use the network; running with a verified prefix does not install dependencies.
Hosted runtime.environment recipes are refused: this is not an arbitrary image
translator or a validated Apptainer/GPU environment builder.

`labs run --run-dir NEW_DIRECTORY` preserves runtime files, results.json,
report.html, run-status.json and output-manifest.json. It rejects an existing run
directory and cannot be combined with --unpack-root. Its records describe local
execution, not a managed Run or independently validated scientific result. Old
--unpack-root and temporary-extraction behavior remains compatible.
Ctrl-C or SIGTERM stops the managed model child and records cancellation. The
scientific execution outcome is recorded separately from command completion.

For Slurm use `sbatch kit/job.slurm /absolute/kit /absolute/inputs.json
/absolute/new-run-directory`, adding site-specific resources/account/partition.
The installed CLI, package, prepared environment and data must be accessible from
the allocated node. Submission is not completion. The wrapper preserves failure
exit status and does not promise preemption recovery. Qualify it on a real cluster
before claiming end-to-end HPC acceptance.
