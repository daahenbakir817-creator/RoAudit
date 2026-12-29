# Command reference

Use a trusted installation outside an unfamiliar checkout. For a first run see [the quick start](../README.md).

```sh
roaudit --version
roaudit rules
roaudit rules RA305
roaudit scan examples/Harbor/client/Board.client.lua
roaudit scan examples/Harbor --project examples/Harbor/default.project.json --config examples/settings.example.toml --html report.html --json snapshot.json --markdown report.md --sarif report.sarif
```

## Options

| Option | Behavior |
| --- | --- |
| `scan [path]` | A folder (default: the current one), one Lua or Luau file, or a place or model file (`.rbxl`, `.rbxlx`, `.rbxm`, `.rbxmx`). |
| `app [path]` | Open RoAudit in your browser and drop files on it. With a path, scan it right away. `--no-browser` only prints the address. |
| `--config FILE` | Use this TOML file. By default `roaudit.toml` in the scan root is used when it exists. `--no-config` turns that off. |
| `--project FILE` | Use this Rojo project from the scan root for imports and client detection. By default `default.project.json` is used, or the only `*.project.json`. An unusable automatic choice is skipped with a message. `--no-project` turns it off. All eligible files under the root are still scanned. |
| `--format text, json, html, markdown, sarif or github` | Choose one stdout format. With a saved report the default text output becomes a summary. `github` prints workflow annotations. |
| `--html FILE`, `--json FILE`, `--text FILE`, `--markdown FILE`, `--sarif FILE` | Combine for one scan. Use .html/.htm, .json, .txt, .md and .sarif/.sarif.json respectively. Use distinct files in existing folders. |
| `--force` | Allow replacement of recognized report files. Each destination is committed separately. Keep irreplaceable files elsewhere. |
| `--baseline FILE` | Compare with a complete schema 1 JSON report. Save the next snapshot under another name. |
| `--new-only` | Requires a baseline. Limits text, Markdown and SARIF results. HTML and JSON retain complete data. |
| `--fail-on info, warning, error or never` | Select one threshold. Default never. A baseline gates new matches only. |
| `--suggestions` | Also list suggestions (severity info) in text and GitHub output. Other formats always contain them. |
| `--include-code` | Put the lines around each finding in the HTML report. Off by default, so a shared report does not contain your code. |
| `--quiet` | Suppress stdout. Diagnostics still go to stderr. |

Exit codes are 0 for a completed scan below the gate, 1 for a triggered gate and 2 for an invalid invocation or incomplete coverage. Missing, empty or fully excluded roots, unreadable sources, invalid suppression directives, unsupported syntax and size limits can cause exit 2. Reports can still be useful when parsing failed. Check stderr and the errors list.

## Configure a team

Save this as `roaudit.toml` in the project root.

```toml
ignore = ["vendor/*", "*.spec.luau"]
max_complexity = 40
include_packages = false

[rules]
RA303 = "error"
RA103 = "off"
```

The first and last sections above are example overrides. Defaults are an empty ignore list, complexity 40, packages excluded and the [catalog severities](rules.md). Values are `info`, `warning`, `error` or `off`. Unknown keys and rule IDs fail the scan. Use a positive integer threshold. Matches use a strict greater-than test.

SARIF and GitHub paths start at the working directory, so run RoAudit from the repository root. Other formats use paths relative to the scan root.

Patterns use Python fnmatchcase against case-sensitive, slash-separated relative paths. `*` can cross slashes. Both a directory name and its slash-suffixed form are tested before descending. Bare `*.spec.luau` includes the root. There is no gitignore interpretation or negation. Discovery omits .git, .hg, .svn, .venv, node_modules and __pycache__. It also omits the folders of Wally and pesde: Packages, ServerPackages, DevPackages, luau_packages, lune_packages, roblox_packages and roblox_server_packages. Include those with `include_packages = true`. Links and Windows reparse points are skipped. Inputs use UTF-8 with optional BOM. Limit each source to 2 MiB.

A single-line comment suppresses one rule on the **next physical line**. Use an actual reason. The reason remains in the source.

```luau
-- roaudit-ignore-next-line RA103 -- Fixed queue capped at four players
table.remove(queue, 1)
```

Place the comment immediately before the flagged line, for example inside a loop. The comment can cover several matches of the same rule on that line. A malformed directive produces a diagnostic. Avoid broad exceptions.

## Compare or gate a branch

Save a private baseline in a trusted location. Run on a second revision of the same root with matching rule settings. The bundled action runs from its own checkout, needs no package download and annotates pull requests:

```yaml
- uses: OWNER/RoAudit@COMMIT
  with:
    path: .
    baseline: ci/baseline.json
    fail-on: warning
```

`path`, `fail-on`, `baseline`, `project` and `config` are the available inputs. With a baseline, only new findings are shown and can fail the job. A file that cannot be read also fails the job, even with `fail-on: never`. GitHub shows a limited number of annotations per step; the log has all of them. In other CI systems, install RoAudit and run `roaudit scan . --baseline ci/baseline.json --new-only --fail-on warning`.

Do not allow a proposed branch to silently replace its own policy or baseline. Review baseline changes independently. The [repository workflow](../.github/workflows/test.yml) tests the tool itself. Neither uploads reports.

Fingerprints combine relative file path, rule ID, a bounded source anchor (up to 256 characters, or the target path for cycle edges) and occurrence count for matching duplicates. The digest tolerates line movement. Renames, edits and reordered identical calls can change or obscure identity. A prior match missing from a parsed file is **resolved** when comparable. This does not certify a fix. Missing files, disabled checks, matching suppressions, changed complexity limits and incomplete cycle coverage can produce **unverified** results. The cycle policy is conservative when any import is unresolved.

## Place and model files

Scripts from a place file are reported by their path in Studio, such as `ServerScriptService.Shop:12`. In JSON, `path` is a unique key such as `ServerScriptService/Shop.server.luau` and `instance` is the readable path. Patterns in `ignore` match the key. The file is only read.

Identical copies of a script are reviewed once. GitHub and SARIF output point to the place file and name the script in the message, because the script has no file of its own.

Settings are read from `roaudit.toml` in the same folder. A folder scan ignores place files, since they often are builds of the same scripts.

Python 3.14 reads the compressed parts of new binary files with its standard library. Older versions use a slower built-in reader with the same result.

## Rojo and locations

A directory with an init script maps to that script. The resolver accepts literal `$path` files and directories within the root, stable local aliases, `script.Parent`, named children, string indices, literal WaitForChild and relative string imports including `@self/`. A Rojo project enables game-root and service paths including `@game/`. Use an explicit `default.project.json` or another project in the same folder. Ambiguous mounts, dynamic requires and dependencies outside the scan remain unresolved. Rojo glob exclusions, metadata, generated sourcemaps, subprojects, runtime moves and instance class overrides are outside the mapping model. Configure exclusions directly. See the [Rojo format](https://rojo.space/docs/v7/project-format/) and [Roblox reference](https://create.roblox.com/docs/reference/engine/globals/LuaGlobals#require).

Positions are one-based Unicode code points. A tab counts as one. Lines include comments and blank lines, without a phantom line after the final newline. Function scores and effort labels are described in [the rule guide](rules.md).

## Troubleshooting

| Symptom | First check |
| --- | --- |
| Command missing | Use the environment's `python -P -m roaudit --version` or the unpacked executable. Check Python is 3.11 or newer. |
| Existing output | Choose another name or use `--force` for a disposable previous report. |
| Empty HTML in a previewer | Open the file locally in a JavaScript-enabled browser. Use Markdown if local scripts are blocked. |
| Too many old warnings | Save a complete baseline, repeat with `--new-only` and inspect coverage. |
| Too few links | Check scan root and project mapping. Look for package exclusions, dynamic imports or duplicate instance names. |
| Parser diagnostic | Check the reported location with official Luau tools. Reduce to an original public fixture before reporting a grammar gap. |
| A gate passes unexpectedly | Check threshold, comparison status, suppressions, disabled rules and exit code. The default has no severity gate. |
