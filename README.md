![RoAudit · Offline code review for Roblox and Luau](docs/images/banner.svg)

# RoAudit for Roblox

**Find the script problems that Studio does not tell you about.** A listener that piles up for every player who joins. A remote that lets a player set their own coins. A data store call that can lose a save. RoAudit reads all scripts of your game, shows the exact line and explains what to do about it.

![The RoAudit panel in Roblox Studio, with a list of findings and one finding explained](docs/images/plugin.png)

Free, open source (MIT) and private: it works on your computer, never runs or changes your scripts, and needs no account. **Version 0.1.0-rc.1, not yet released.**

## Choose how to use it

| You | Use | Start |
| --- | --- | --- |
| Work in Roblox Studio | **Studio plugin** | [Install the plugin](docs/install.md#studio-plugin) |
| Want to check a saved game on Windows | **RoAudit app** | [Download, extract, double-click](docs/install.md#windows-app) |
| Use Rojo, Git or CI | **Command line** | [Install with Python](docs/install.md#command-line) |

All three use the same 20 checks. The plugin and the command line are compared automatically and must report the same findings.

### In Studio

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

We ran it on 17 public projects and read the findings. It found real mistakes, such as a shop calendar with the same date twice and a game that loads player data without handling errors. It also reported things that do not matter. The [measurements](BENCHMARKS.md) and [limits](KNOWN_LIMITATIONS.md) are public, including what did not work.

Use it next to Studio's Script Analysis and [Selene](https://github.com/Kampfkarren/selene), which check general Luau mistakes. [How RoAudit compares](RESEARCH.md).

## For teams

Older projects start with many findings. Save them once and review only what is new:

```sh
roaudit scan . --json before.json
roaudit scan . --baseline before.json --new-only --fail-on warning
```

This repository is also a GitHub Action that marks the affected lines. Replace the placeholders with the repository owner and a commit you reviewed:

```yaml
- uses: actions/checkout@v7
- uses: OWNER/RoAudit@COMMIT
  with:
    fail-on: error
```

## Help improve it

The most useful contribution is a small example where RoAudit is wrong. You do not need to know Python. See [Contributing](CONTRIBUTING.md).

[All checks](docs/rules.md) · [Command reference](docs/usage.md) · [Architecture](ARCHITECTURE.md) · [Tests](TEST_PLAN.md) · [Roadmap](ROADMAP.md) · [Changes](CHANGELOG.md) · [Security](SECURITY.md) · [License](LICENSE)

Independent community project, not affiliated with Roblox or the projects used for testing.
