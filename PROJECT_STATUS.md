# Project status

Last updated 29 December 2026. Version 0.1.0-rc.1, local only. Nothing has been published.

**State:** a working release candidate for a small trial. It is not yet proven in daily use by other developers.

## Works, with evidence in [TEST_PLAN.md](TEST_PLAN.md) and [BENCHMARKS.md](BENCHMARKS.md)

- 19 rules, each with an explanation, fix, example, limits and tests
- Scan with automatic settings and Rojo project, baselines, suppressions, severity gate
- Text, Markdown, JSON, SARIF, GitHub annotations and an interactive HTML report
- `pip install .`, single-file `.pyz`
- 94 tests, browser test, field validation on eight public projects

## Not proven

- Six of the nine newest rules (RA202, RA306, RA307, RA308, RA402, RA501) found nothing in the public projects, so their value in real games is unknown.
- The GitHub workflow and action have never run on GitHub. Linux, macOS and Python 3.11, 3.12 and 3.14 are untested.
- The optional Windows package (`scripts/windows.py`) was not rebuilt after the latest changes.

## Not built, on purpose or for later

Studio plugin, asset and instance checks, unused code detection, nested Rojo projects, and an overall score. Reasons are in [ROADMAP.md](ROADMAP.md) and [ARCHITECTURE.md](ARCHITECTURE.md).

## Decisions for the owner

1. Approve publication, the repository owner and name, and the MIT license.
2. Choose the public commit identity. Commits now use the placeholder `RoAudit Maintainers`.
3. Find three to five developers willing to try it on a real project.

## Next step

Run a trial on a real project the owner chooses, and record wrong and missing findings. Until then, prefer fixing over adding rules.
