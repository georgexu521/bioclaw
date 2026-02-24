# Workspace Hygiene Rules

These rules keep this repository clean when an AI agent runs local tasks.

## File placement

- Write temporary files only under `.tmp/` or `workspace/.tmp/`.
- Write caches only under `.cache/` or `workspace/.cache/`.
- Write logs only under `.logs/` or `workspace/.logs/`.
- Write generated artifacts only under `.artifacts/` or `workspace/.artifacts/`.
- Keep one-off helper scripts under `scripts/tmp/` with a date prefix.
- Do not write throwaway files to repository root or source directories.

## Script lifecycle

- Delete one-off scripts after use unless explicitly needed for reuse.
- If a one-off script is kept, keep it in `scripts/tmp/` and include a short header comment with purpose.

## Safety checks

- Before creating a new file, prefer an existing path in the allowed scratch directories.
- Prefer updating existing scripts over creating additional ad-hoc files.
