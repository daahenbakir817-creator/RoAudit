![RoAudit · Offline code review for Roblox and Luau](docs/images/banner.svg)

# RoAudit for Roblox

**Review Roblox scripts before you ship a change.** A listener that piles up for every player who joins. A remote that lets a player set their own coins. A data store call that can lose a save. RoAudit reads all scripts of your game, shows the exact line and explains what to do about it.



Free, open source (MIT) and private: it works on your computer, never runs or changes your scripts, and needs no account. **[Public pre-release v0.1.0-rc.1](https://github.com/daahenbakir817-creator/RoAudit/releases/tag/v0.1.0-rc.1)**

[Download Windows x64](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/RoAudit-windows-x64.zip) · [Studio plugin](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/RoAudit.rbxmx) · [Python archive](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/roaudit.pyz) · [Checksums](https://github.com/daahenbakir817-creator/RoAudit/releases/download/v0.1.0-rc.1/SHA256SUMS.txt)

## Choose how to use it

| You | Use | Start |
| --- | --- | --- |
| Work in Roblox Studio | **Studio plugin** | [Install the plugin](docs/install.md#studio-plugin) |
| Want to check a saved game on Windows | **RoAudit app** | [Download, extract, double-click](docs/install.md#windows-app) |
| Use Rojo, Git or CI | **Command line** | [Install with Python](docs/install.md#command-line) |

All three offer **23 checks**. The Luau and Python engines agreed on 17 public checkouts and the Harbor examples in the [latest comparison](BENCHMARKS.md). Studio settings, package exclusions and available scripts can change the results.

## Try it in a minute

From a checkout with Python 3.11 or later, run the bundled example without installing dependencies.

```sh
cd src
python -m roaudit scan ../examples/Harbor.rbxlx --html ../report.html
cd ..
```

Open `report.html` locally. Harbor deliberately contains **16 problems and 3 suggestions across 12 scripts**. Expand a row to see the reasoning. Some repeated locations share a row. Do not deploy the example.

![RoAudit desktop report for the Harbor fixture](docs/images/report-1440.png)

[Sample report](docs/example/report.html) · [Compare revisions](docs/example/comparison.html) · [Mobile screenshot](docs/images/report-390.png) · [Install and build](docs/install.md)

The local app displays nearby code. Its saved report omits those excerpts. The CLI includes them only with `--include-code`. Keep reports private because paths and relationships can identify your project.

### In Studio

![RoAudit panel reviewing Harbor in Studio](docs/images/plugin.png)

This capture shows the current panel mounted in an isolated Studio test place. The complete installed toolbar and editor integration still need a live acceptance test.

Open the RoAudit panel and choose **Scan this place**. Open a finding to read why it matters, then jump to the line. Findings can also appear in the script editor, next to Studio's own warnings.

### In your browser

Drop a place file (`.rbxl`, `.rbxlx`), a model file or a project folder on the page. No file at hand? Try the example game.

![The RoAudit start page, where a place file can be dropped](docs/images/app.png)

### On the command line

```sh
roaudit scan game.rbxl
roaudit scan . --html report.html
```

RoAudit finds your Rojo project and `roaudit.toml` by itself. See the [command reference](docs/usage.md).

## What it finds

| Area | Checks |
| --- | --- |
| Security | [RA502](docs/rules.md#ra502) hidden code in free models · [RA503](docs/rules.md#ra503) code loaded from someone else's asset · [RA501](docs/rules.md#ra501) a remote that lets a cheater choose a value |
| Player data | [RA310](docs/rules.md#ra310) a failed load that can wipe saved data · [RA307](docs/rules.md#ra307) data store request without error handling · [RA308](docs/rules.md#ra308) competing `ProcessReceipt` callbacks |
| Memory | [RA201](docs/rules.md#ra201) listener added every frame · [RA202](docs/rules.md#ra202) service listener added for every player, event or interface |
| Structure | [RA401](docs/rules.md#ra401) circular `require` · [RA402](docs/rules.md#ra402) client code reading a server-only container · [RA404](docs/rules.md#ra404) one script copied into many objects |
| Performance | [RA101](docs/rules.md#ra101) tree traversal every frame · [RA102](docs/rules.md#ra102) instances created every frame · [RA103](docs/rules.md#ra103) `table.remove(list, 1)` in a loop · [RA104](docs/rules.md#ra104) parent passed to `Instance.new` |
| Roblox | [RA301](docs/rules.md#ra301) legacy `wait`, `spawn`, `delay` · [RA304](docs/rules.md#ra304) yield in a render callback · [RA305](docs/rules.md#ra305) unchecked `WaitForChild` timeout · [RA306](docs/rules.md#ra306) `InvokeClient` · [RA309](docs/rules.md#ra309) deprecated APIs |
| Quality | [RA302](docs/rules.md#ra302) very complex function · [RA303](docs/rules.md#ra303) repeated table key · [RA403](docs/rules.md#ra403) duplicated function |

![A finding in the HTML report, with the reason, advice and an example](docs/images/guidance.png)

## How far can you trust it?

A finding points to a known risky pattern. It is not proof of a bug, and an empty report is not proof that everything works. RoAudit prefers to stay silent when it is unsure, so it misses problems too.

We scanned 17 public projects and manually reviewed a sample during development. It found real mistakes, such as a shop calendar with the same date twice and a game that loads player data without handling errors. It also reported things that do not matter. The [measurements](BENCHMARKS.md) and [limits](KNOWN_LIMITATIONS.md) are public, including what did not work.

Use it next to Studio's Script Analysis and [Selene](https://github.com/Kampfkarren/selene), which check general Luau mistakes. [How RoAudit compares](RESEARCH.md).

## For teams

Older projects start with many findings. Save them once and review only what is new:

```sh
roaudit scan . --json before.json
roaudit scan . --baseline before.json --new-only --fail-on warning
```

This repository is also a GitHub Action that marks the affected lines. This example pins the first preview by commit.

```yaml
- uses: actions/checkout@v7
- uses: daahenbakir817-creator/RoAudit@ce8a8ddf42b2df7248da972530b6ff6e9bdc941c
  with:
    fail-on: error
```

## Help improve it

The most useful contribution is a small example where RoAudit is wrong. You do not need to know Python. See [Contributing](CONTRIBUTING.md).

[All checks](docs/rules.md) · [Command reference](docs/usage.md) · [Architecture](ARCHITECTURE.md) · [Tests](TEST_PLAN.md) · [Roadmap](ROADMAP.md) · [Changes](CHANGELOG.md) · [Security](SECURITY.md) · [License](LICENSE)

Independent community project, not affiliated with Roblox or the projects used for testing.
