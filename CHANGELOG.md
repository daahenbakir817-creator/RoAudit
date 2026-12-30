# Release notes

## 0.1.0-rc.1 · Public pre-release

[Download this preview](https://github.com/daahenbakir817-creator/RoAudit/releases/tag/v0.1.0-rc.1).

**Three ways to use it**
- Roblox Studio plugin with search, filters, explanations, line navigation and optional findings in the script editor.
- Local app for the browser with drag and drop. A portable Windows package needs no installation.
- Command line, single-file archive and GitHub Action.

**Input**
- Place and model files: `.rbxl`, `.rbxlx`, `.rbxm` and `.rbxmx`, with the instance path of each script.
- Folders with Luau files and an optional Rojo project.

**Checks and reports**
- 23 checks for security, player data, memory, structure, performance, Roblox APIs and quality.
- Repeated findings of one check in one script are shown as one topic.
- Text, Markdown, JSON, SARIF, GitHub annotations and an interactive HTML report.
- Baselines, explained exceptions, rule settings and a severity gate.

The [defect register](DEVELOPMENT_WORKFLOWS.md) lists what reviews and field tests corrected. The JSON format and fingerprints may change before 1.0.
