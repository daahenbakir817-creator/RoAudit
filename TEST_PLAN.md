# Test plan and latest results

| Level | What it covers | Command |
| --- | --- | --- |
| Unit and project tests | Rules, parser, resolver, settings, baselines, safe output, privacy | `python -m unittest discover -s tests` |
| Regressions | One test per defect in the [register](DEVELOPMENT_WORKFLOWS.md) | included above |
| Documentation | Every rule documented, local links exist, versions agree | included above |
| Examples | Published example reports match the code | `python scripts/examples.py --check` |
| Browser | HTML report on five screen sizes, themes, keyboard, filters, no network, hostile paths | `python scripts/test_browser.py --browser PATH` (needs Playwright) |
| Field validation | Speed and findings on pinned public projects | [BENCHMARKS.md](BENCHMARKS.md) |

Set `PYTHONPATH=src` or install the project first.

## Latest results · 29 December 2026 · Windows 11, CPython 3.13.17

| Check | Result |
| --- | --- |
| Tests | 94 passed |
| Regression tests on the code before the review | 13 of the 13 review defects run there fail, as intended. The speed test (D3) was not rerun; the reviewer measured the old times |
| Example check | Passed |
| Browser, Microsoft Edge (Chromium 159) | Passed |
| `pip install .` in a clean environment | Passed |
| Portable `.pyz` | Works; two builds were identical |
| Action script | Run locally in Bash: gate, baseline, invalid path and hostile folder |

## Not tested

- Linux, macOS and other Python versions. The workflow covers them but has never run, because the repository is not published.
- The action on GitHub itself.
- Screen readers, and browsers other than Edge.
- The portable Windows package from `scripts/windows.py`, after the latest changes.
- Trees were compared with expectations by hand and in tests, not with the official Luau parser.
