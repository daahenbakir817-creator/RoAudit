![RoAudit · Offline code review for Roblox and Luau](docs/images/banner.svg)

# RoAudit for Luau

Find a new frame callback that traverses the whole world, a listener that gets connected every frame, or a circular import before a change lands. Save one scan as a baseline and review what changed in the next one.

**0.1.0-rc.1** · Local CLI · Python 3.11+ or Windows x64 preview · MIT · No runtime packages, account or network required

[View a real report](docs/images/report-1440.png) · [Rule reference](docs/rules.md) · [Configuration](docs/usage.md) · [Validation](BENCHMARKS.md) · [Known limits](KNOWN_LIMITATIONS.md)

## First scan

Use the extracted release or repository root. To try the CLI from source with no package installation, run the following in a terminal with Python 3.11 or newer.

```sh
cd src
python -m roaudit scan ../examples/Harbor --project ../examples/Harbor/default.project.json --html ../report.html
cd ..
```

Use `python3` on systems where that is your Python 3 command. Open **report.html** in a browser. The original Harbor example is a review fixture with 7 files, 10 findings and 3 resolved links. It deliberately contains faulty patterns. Keep it out of a live place.

**Windows x64** · Extract the optional portable ZIP. From the extracted folder, use PowerShell.

```powershell
.\runtime\python.exe -B -m roaudit scan examples\Harbor --project examples\Harbor\default.project.json --html report.html
```

**Python installation** · In an activated virtual environment, install the downloaded wheel offline or build from a checkout. Choose one command.

```sh
python -m pip install --no-index --no-deps ./roaudit-0.1.0rc1-py3-none-any.whl
```

```sh
python -m pip install .
```

The source install may fetch the pinned build backend. The wheel has no runtime dependencies. The commands below use the installed `roaudit` entry point. In the portable Windows folder use `.\runtime\python.exe -B -m roaudit` in its place. With the single-file Python archive use `python roaudit.pyz` instead.

![The Harbor scan shows the ten review locations, file counts and filters](docs/images/report-1440.png)

## Review a change

Run from the root of your Roblox project. Use the same folder and options on both revisions.

```sh
roaudit scan . --json before.json
# After editing or switching branches
roaudit scan . --baseline before.json --new-only --html changes.html --fail-on warning
roaudit rules RA201
```

With a baseline, only new findings trigger the severity gate. The interactive report retains the full comparison. Exit 0 means the scan completed within your policy, 1 means the gate fired, and 2 means the scan or input was incomplete. A scan without `--fail-on` accepts all severity levels.

Open an item for a small example and a reason to double-check it. The **Files** view shows function complexity. **Dependencies** traces resolved imports. **Quick wins** selects high-confidence patterns with small suggested edits. [Compare two scans from the example](docs/example/comparison.html) by downloading the HTML and opening it locally.

![Expanded connection guidance in the light theme](docs/images/guidance.png)

## What the results mean

- **Frame work and resource use** · Recognized RunService callbacks, repeated traversal and creation, discarded listeners, render waits and queue operations.
- **Roblox and code quality** · Timed child lookups, deprecated scheduler calls, repeated explicit keys and configurable complexity.
- **Project structure** · Literal and instance-based imports, optional Rojo mappings and initialization cycles. Unresolved references remain visible.
- **Adoption** · Explained one-line exceptions, per-rule overrides, JSON baselines, Markdown summaries, SARIF 2.1.0 and an offline HTML report.

RoAudit reads local `.lua` and `.luau` files. It never runs project scripts or edits them. Only explicit report destinations are written. No telemetry or remote source uploads. **Reports are private project metadata.** They include relative paths, locations and module relationships. JSON and SARIF also include one-way finding fingerprints. Review reports before sharing.

The parser covers a practical Luau subset. A finding identifies a pattern. Use Studio and profiling to validate behavior, cost and ownership. A clean report cannot establish the absence of bugs, memory retention or slow frames. See [measurements and manual checks](BENCHMARKS.md), [the test record](TEST_RESULTS.md) and [trade-offs with other tools](RESEARCH.md).

## Project guide

[Command reference and troubleshooting](docs/usage.md) · [Mobile screenshot](docs/images/report-390.png) · [Architecture](ARCHITECTURE.md) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [Roadmap](ROADMAP.md) · [Release notes](CHANGELOG.md) · [License](LICENSE)

Independent community tooling. No affiliation with Roblox or the projects used for validation.
