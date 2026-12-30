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

## Latest results · 30 December 2026

| Check | Result |
| --- | --- |
| Windows 11 unit suite | 141 passed on CPython 3.13.17 from source and an offline wheel install, and 141 on 3.14.11 from the extracted portable runtime |
| Generated examples and plugin catalog | Both check scripts passed |
| Luau | All plugin sources compiled. The parity harness reported no extra or missing records across both Harbor inputs, the snippet suite and 17 public projects |
| Studio Edit mode | Harbor fixture with current module sources under TestService. Session.scan and Interface.mount rendered 19 findings in 17 groups across 12 scripts. Nine test modules skipped as packages. Screenshot captured in this session |
| Edge 159 | Report at widths 320, 390, 768, 1024 and 1440. Search, filters, keyboard expansion, dependencies, pagination, comparisons, offline requests and HTML isolation passed |
| Local app | Example, file, folder, drop, error handling, report download and rescan passed |
| Packages | Both Windows ZIP and Python archive produced identical SHA-256 digests on repeat builds. Wheel, portable runtime and Python archive generated identical HTML for the same input path |
| Field and size tests | See [benchmarks](BENCHMARKS.md) |

## Open checks

The Studio test used a temporary panel host and in-memory settings in a dedicated example place. The Studio plugin authoring API denied permission. Installation, toolbar mounting, persistent settings, script navigation and inline diagnostics remain unverified in a live installed plugin. No private place was used. Linux, macOS, hosted GitHub Actions, screen readers and other browsers remain unverified during this pass.
