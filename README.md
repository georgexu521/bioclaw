# bioclaw (v1 scaffold)

`bioclaw` is a Linux-server CLI for bioinformatics workflows with a workspace safety boundary, persistent memory files, and auditable execution logs.

This repository now uses a modular layout inspired by OpenClaw's control-plane split:

- `bioclaw.py`: thin CLI entrypoint.
- `bioclaw_app/cli`: command parsing and handlers.
- `bioclaw_app/core`: workspace policy, memory, audit, execution, metadata.
- `bioclaw_app/pipelines`: built-in pipeline templates.
- `bioclaw_app/daemon`: `bioclawd` queue/control service.

Beginner guide:

- `docs/getting-started-zh.md`
- `docs/admin-guide-zh.md`
- `docs/quickstart-onepage-zh.md`

## v1 scope implemented

- Workspace initialization and fixed root config.
- Workspace path boundary checks for pipeline input/output parameters.
- Unified execution commands: `exec` and `run`.
- Optional daemon mode: queued execution via `daemon start/submit/jobs/job/cancel/retry/stop`.
- Resource limits: timeout, CPU seconds, memory (RLIMIT_AS).
- Safe-exec policy with deny patterns for destructive commands.
- Audit log with hash chaining at `.bioclaw/audit/audit.jsonl`.
- Persistent memory files:
  - `MEMORY.md`
  - `memory/daily/YYYY-MM-DD.md`
  - `memory/projects/<project>.md`
- Memory search and auto-context retrieval before command execution.
- Built-in pipeline templates:
  - `qc`: `fastqc {input} -o {output_dir}`
  - `align`: `bwa mem {reference} {input_r1} {input_r2} > {output_sam}`
- Run metadata capture at `.bioclaw/runs/<timestamp>.json`.

## Quick start

```bash
cd /path/to/workspace
python3 bioclaw.py init
python3 bioclaw.py remember add --scope longterm "Use GRCh38 as default reference build."
python3 bioclaw.py exec --project demo "echo hello bioclaw"
python3 bioclaw.py run qc --project demo --param input=data/sample_R1.fastq.gz --param output_dir=results/qc
python3 bioclaw.py daemon start
# in another terminal:
python3 bioclaw.py daemon submit --project demo "echo queued-run"
python3 bioclaw.py daemon jobs
python3 bioclaw.py daemon stop
python3 bioclaw.py logs --tail 10
python3 bioclaw.py status --tail 10
```

## Command reference

```bash
python3 bioclaw.py init [--workspace PATH] [--force] [--timeout-sec N] [--cpu-seconds N] [--memory-mb N]
python3 bioclaw.py doctor [--workspace PATH] [--min-free-gb N] [--strict]
python3 bioclaw.py exec [--workspace PATH] [--project NAME] [--timeout-sec N] [--cpu-seconds N] [--memory-mb N] "<shell-command>"
python3 bioclaw.py run [--workspace PATH] [--project NAME] PIPELINE --param key=value [--param key=value...]
python3 bioclaw.py wizard qc [--workspace PATH] [--project NAME] [--input FASTQ] [--output-dir DIR] [--run-now]
python3 bioclaw.py wizard align [--workspace PATH] [--project NAME] [--reference REF] [--input-r1 R1] [--input-r2 R2] [--output-sam SAM] [--run-now]
python3 bioclaw.py wizard variant [--workspace PATH] [--project NAME] [--reference REF] [--input-bam BAM] [--output-vcf VCF] [--run-now]
python3 bioclaw.py wizard report [--workspace PATH] [--project NAME] [--limit N] [--output REPORT.md] [--print]
python3 bioclaw.py wizard install-tools [--workspace PATH]
python3 bioclaw.py wizard setup-project [--workspace PATH] [--project NAME]
python3 bioclaw.py logs [--workspace PATH] [--tail N]
python3 bioclaw.py status [--workspace PATH] [--tail N]
python3 bioclaw.py daemon start [--workspace PATH]
python3 bioclaw.py daemon submit [--workspace PATH] [--project NAME] [--timeout-sec N] [--cpu-seconds N] [--memory-mb N] [--priority N] "<shell-command>"
python3 bioclaw.py daemon jobs [--workspace PATH] [--status STATUS] [--sort-by {created_at,priority,status}] [--order {asc,desc}] [--limit N]
python3 bioclaw.py daemon jobs [--workspace PATH] --watch [--interval N] [--status STATUS] [--sort-by {created_at,priority,status}] [--order {asc,desc}] [--limit N]
python3 bioclaw.py daemon job [--workspace PATH] [--tail N] <job_id>
python3 bioclaw.py daemon cancel [--workspace PATH] <job_id>
python3 bioclaw.py daemon retry [--workspace PATH] <job_id>
python3 bioclaw.py daemon stop [--workspace PATH]
python3 bioclaw.py remember add [--workspace PATH] --scope {longterm,daily,project} [--project NAME] "text"
python3 bioclaw.py remember search [--workspace PATH] [--project NAME] [--limit N] "query"
python3 bioclaw.py remember get [--workspace PATH] --scope {longterm,daily,project} [--project NAME] [--date YYYY-MM-DD]
```

## Security notes

- This scaffold enforces workspace boundaries at the application layer for managed path arguments.
- For stronger isolation, run `bioclaw` under a dedicated Linux user and pair with container/chroot/namespace controls.
- Do not run as `root`.
- `exec`/`daemon submit` reject commands matching deny patterns in `.bioclaw/config.json -> execution_policy`.
- Daemon control endpoint is stored in `.bioclaw/daemon/endpoint.json` (prefers Unix socket; falls back to loopback TCP if needed).
- Daemon control requests are authenticated with a per-start token stored in `.bioclaw/daemon/endpoint.json` (file mode `600` when supported).
- Per-job logs are stored in `.bioclaw/daemon/logs/<job_id>.log`.
- Job priority is integer-based (`--priority`), and lower values run first.
- On daemon restart, unfinished jobs (`queued/running/canceling`) are recovered and re-queued.
- `max_concurrency=0` is supported (jobs remain queued until workers are enabled).

## Directory layout

```text
repo/
  bioclaw.py
  bioclaw_app/
    cli/
      main.py
    core/
      audit.py
      constants.py
      executor.py
      memory.py
      metadata.py
      time_utils.py
      workspace.py
    pipelines/
      builtin.py
    daemon/
      README.md

workspace/
  MEMORY.md
  memory/
    daily/
      YYYY-MM-DD.md
    projects/
      <project>.md
  .bioclaw/
    config.json
    audit/
      audit.jsonl
    runs/
      YYYYMMDD-HHMMSS.json
```

## Development

Install in editable mode (with test dependencies):

```bash
python3 -m pip install -e .[dev]
```

Run tests:

```bash
pytest -q
```

You can also use the console entrypoint after install:

```bash
bioclaw --help
```
