# Contributing to BioClaw

Thanks for your interest in improving BioClaw.

## What We Value

- Safety-first behavior in real project environments
- Clear, reproducible engineering changes
- Practical improvements for teaching and research workflows

## Ways to Contribute

- Report bugs via [Issues](https://github.com/georgexu521/bioclaw-cli/issues)
- Propose enhancements or UX improvements
- Improve docs (especially setup, troubleshooting, and safety sections)
- Add tests for edge cases and regression risks

## Development Setup

```bash
python -m pip install -e .[dev]
pytest -q
ruff check .
mypy
```

## Pull Request Checklist

- Keep changes focused and explain user impact in the PR description
- Add or update tests when behavior changes
- Keep docs aligned with runtime behavior
- Ensure `pytest`, `ruff`, and `mypy` pass locally

## Scope Guidance

Good first contributions:

- CLI ergonomics and error message clarity
- docs consistency and examples
- provider/configuration validation improvements

Before large architectural changes, open an issue first to discuss direction.
