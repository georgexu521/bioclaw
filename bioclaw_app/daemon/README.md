# bioclaw daemon

This folder provides a minimal `bioclawd` control-plane service:

- Unix socket API: `submit`, `jobs`, `job`, `cancel`, `retry`, `ping`, `stop`.
- In-process queue with worker threads (`max_concurrency` from workspace config).
- Persistent job state snapshot at `.bioclaw/daemon/jobs.json`.
- Per-job execution logs at `.bioclaw/daemon/logs/<job_id>.log`.
- Integer priority queue (lower value executes first).
- Restart recovery re-queues unfinished jobs.
- `max_concurrency=0` keeps jobs queued without execution.
- Daemon requests require an auth token from `.bioclaw/daemon/endpoint.json`.
