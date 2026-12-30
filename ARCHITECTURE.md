# Architecture

```text
files ──> sources, place ──> engine ──> syntax (lexer, parser, bindings)
            │   ──> flow ──> rules, roblox (findings per file)
            │   ──> graph (imports, cycles, Rojo mapping)
            │   ──> cross-file checks, suppressions, baseline
            v
         report data ──> exports (text, Markdown, SARIF, GitHub, JSON)
                    ──> report (HTML)
```

| Module | Responsibility |
| --- | --- |
| `syntax/lexer.py`, `syntax/parser.py`, `syntax/nodes.py` | Turn Luau into a tree. Each `Name` carries its local binding, or `None` for a global. Knows nothing about Roblox. |
| `flow.py` | Shared reasoning: aliases, services, which function a call runs, and guards that make code run once. |
| `rules.py` | General and frame-callback rules, and complexity. |
| `roblox.py` | Lifecycle, networking, data, API and structure rules, client detection, function digests. |
| `graph.py` | Rojo mounts, `require` resolution and cycle detection. |
| `sources.py` | Finds Luau text in folders, place files or memory. |
| `place.py`, `zstd.py` | Read scripts from XML and binary place and model files. |
| `app.py`, `assets/app.*` | Local server and page for drag and drop. |
| `engine.py` | Settings, scanning, cross-file findings, suppressions and baseline comparison. |
| `exports.py`, `report.py`, `assets/` | Rendering only. |
| `cli.py` | Arguments, safe report writing and exit codes. |

## Studio plugin

`plugin/src` holds a Luau version of the same engine: `Syntax`, `Flow`, `Rules` and `Engine` mirror the Python modules. `Catalog` is generated from the Python rules, so texts have one source. `Project` reads the open place, `Interface` draws the panel, `Session` connects them, and `Main` holds the few lines that need a plugin object.

Two versions of the rules can drift apart. `scripts/parity.py` prevents that: it runs both on the example, on every snippet of the unit tests and on any extra project, and fails on a single different finding. **Change a rule in both places.**

## Decisions

- **Python standard library only.** Nothing to install beyond Python, and nothing to audit but this repository. The cost is speed and the need for Python.
- **Own parser.** Rules need resolved locals, parents and positions without a native binary. The cost is following Luau syntax changes.
- **Precision over recall.** A rule stays silent when a value or receiver is unknown.
- **No overall score.** A single number would suggest measured quality. Reports show counts by severity, coverage and complexity per function instead.
- **Source excerpts.** Local app views can show code. Saved app reports omit it. CLI HTML includes it only with `--include-code`. Paths and fingerprints still deserve protection.
- **The app runs in the browser.** It needs no graphical toolkit and looks the same everywhere. The server accepts only this computer, a random address and its own page.
- **Read-only.** Only report files named on the command line are written. Existing files are replaced only with `--force`, and only when they are recognized reports.

## Adding a rule

1. Add metadata to `RULES` in `rules.py` or `roblox.py`: name, severity, confidence, explanation, fix, before, after and limitation.
2. Yield the rule ID and node from `analyze`. Cross-file rules collect data in `engine.py` and belong in `PROJECT_WIDE`.
3. Make the same change in `plugin/src/Rules.luau`, run `scripts/plugin.py` and check with `scripts/parity.py`.
4. Add positive and negative tests. The catalog test checks that *before* triggers the rule and *after* does not.
5. Document it in `docs/rules.md`. A test fails if the section is missing.
6. Measure it as described in [TEST_PLAN.md](TEST_PLAN.md).
