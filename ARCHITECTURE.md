# Architecture

```text
files ──> engine ──> syntax (lexer, parser, bindings)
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
| `engine.py` | File discovery, settings, scanning, cross-file findings, suppressions and baseline comparison. |
| `exports.py`, `report.py`, `assets/` | Rendering only. |
| `cli.py` | Arguments, safe report writing and exit codes. |

## Decisions

- **Python standard library only.** Nothing to install beyond Python, and nothing to audit but this repository. The cost is speed and the need for Python.
- **Own parser.** Rules need resolved locals, parents and positions without a native binary. The cost is following Luau syntax changes.
- **Precision over recall.** A rule stays silent when a value or receiver is unknown.
- **No overall score.** A single number would suggest measured quality. Reports show counts by severity, coverage and complexity per function instead.
- **No source in reports.** Findings hold positions and one-way fingerprints, so a leaked report does not leak code.
- **Read-only.** Only report files named on the command line are written. Existing files are replaced only with `--force`, and only when they are recognized reports.

## Adding a rule

1. Add metadata to `RULES` in `rules.py` or `roblox.py`: name, severity, confidence, explanation, fix, before, after and limitation.
2. Yield the rule ID and node from `analyze`. Cross-file rules collect data in `engine.py` and belong in `PROJECT_WIDE`.
3. Add positive and negative tests. The catalog test checks that *before* triggers the rule and *after* does not.
4. Document it in `docs/rules.md`. A test fails if the section is missing.
5. Measure it as described in [TEST_PLAN.md](TEST_PLAN.md).
