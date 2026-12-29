![RoAudit · Offline code review for Roblox and Luau](docs/images/banner.svg)

# RoAudit for Luau

RoAudit reads the Luau files of a Roblox project and points out problems that span events, remotes, data stores and modules: a listener that piles up for every player who joins, a remote that trusts a number from the client, a client script that looks inside ServerStorage. It complements Studio's Script Analysis and [Selene](https://github.com/Kampfkarren/selene), which already cover general Luau lints.

**0.1.0-rc.1, not yet released** · Python 3.11+ · MIT · No dependencies, account, telemetry or network access · Never runs or edits your code

![Report for the example project with its findings, file coverage and filters](docs/images/report-1440.png)

## Try it

From a checkout of this repository, with Python 3.11 or newer:

```sh
python -m pip install .
roaudit scan examples/Harbor --html report.html
```

Open `report.html` in a browser. The bundled Harbor project contains deliberate mistakes: 10 files, 16 findings.

Prefer one file without installing anything? Build and run a portable archive:

```sh
python scripts/zipapp.py roaudit.pyz
python roaudit.pyz scan examples/Harbor
```

Use `python3` where that is the name of your Python 3 command.

## Scan your game

RoAudit works on `.lua` and `.luau` files on disk, such as a [Rojo](https://rojo.space) project. Run it from the project root:

```sh
roaudit scan .
```

It finds `default.project.json` and `roaudit.toml` by itself and tells you when it uses them. The Rojo file lets it follow `require` calls through game services and see which scripts run on the client.

## What it checks

| Area | Checks |
| --- | --- |
| Resources | [RA201](docs/rules.md#ra201) listener added every frame · [RA202](docs/rules.md#ra202) service listener added for every player or event |
| Security | [RA501](docs/rules.md#ra501) remote handler acts on an unchecked client value |
| Data | [RA307](docs/rules.md#ra307) data store request without error handling · [RA308](docs/rules.md#ra308) competing `ProcessReceipt` callbacks |
| Structure | [RA401](docs/rules.md#ra401) circular `require` · [RA402](docs/rules.md#ra402) client code reading a server-only container · [RA404](docs/rules.md#ra404) one script copied into many objects |
| Performance | [RA101](docs/rules.md#ra101) tree traversal every frame · [RA102](docs/rules.md#ra102) instances created every frame · [RA103](docs/rules.md#ra103) `table.remove(list, 1)` in a loop · [RA104](docs/rules.md#ra104) parent passed to `Instance.new` |
| Roblox | [RA301](docs/rules.md#ra301) legacy `wait`, `spawn`, `delay` · [RA304](docs/rules.md#ra304) yield in a render callback · [RA305](docs/rules.md#ra305) unchecked `WaitForChild` timeout · [RA306](docs/rules.md#ra306) `InvokeClient` · [RA309](docs/rules.md#ra309) deprecated APIs |
| Quality | [RA302](docs/rules.md#ra302) complex function · [RA303](docs/rules.md#ra303) repeated table key · [RA403](docs/rules.md#ra403) duplicated function |

`roaudit rules RA202` explains one check with an example, a fix and its known limits.

![An opened finding with the reason, advice and a before and after example](docs/images/guidance.png)

## Adopt it in an existing project

An older project may start with many findings. Save them once and review only what is new:

```sh
roaudit scan . --json before.json
# later, or on another branch
roaudit scan . --baseline before.json --new-only --fail-on warning
```

Exit code 0 means the scan passed, 1 means a finding reached `--fail-on`, and 2 means the scan was invalid or incomplete. Reports are also available as Markdown, SARIF and JSON. See the [command reference](docs/usage.md) for settings, one-line exceptions and troubleshooting.

## GitHub Actions

The repository doubles as an action that annotates the affected lines. Replace the placeholders with the repository owner and a commit you reviewed:

```yaml
- uses: actions/checkout@v7
- uses: OWNER/RoAudit@COMMIT
  with:
    path: .
    fail-on: error
```

## Read this before trusting a result

A finding shows a pattern in the code. It does not prove a leak, an exploit or a slow frame, and a clean report does not prove their absence. Confirm with Studio and the [Roblox profiling tools](https://create.roblox.com/docs/performance-optimization). On eight public projects, two broad checks (RA301 and RA302) produced most findings; the more specific checks fired rarely. The [measurements](BENCHMARKS.md) and [known limitations](KNOWN_LIMITATIONS.md) give the details.

Reports list file paths, locations and module links, so review them before sharing. They never contain your source code.

## Project

[Rules](docs/rules.md) · [Usage](docs/usage.md) · [Architecture](ARCHITECTURE.md) · [Testing](TEST_PLAN.md) · [Contributing](CONTRIBUTING.md) · [Roadmap](ROADMAP.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md) · [Comparison with other tools](RESEARCH.md) · [License](LICENSE)

Independent community project, not affiliated with Roblox or the projects used for validation.
