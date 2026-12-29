# Release notes

## 0.1.0-rc.1 · Local candidate · 2026-12-29

First review candidate. Python package version `0.1.0rc1`. No public release yet.

- Added 19 checks for resources, security, data stores, project structure, performance, Roblox API use and code quality.
- Added deterministic local scans, optional Rojo mappings, TOML policy, explained suppressions, baseline differences and severity gates.
- Added terminal, Markdown, SARIF, JSON, GitHub annotation and interactive offline HTML outputs with a ten-file example.
- Added automatic use of `roaudit.toml` and the Rojo project in the scan root, and a GitHub Action.
- Corrected 16 defects found in review and field validation. See the [register](DEVELOPMENT_WORKFLOWS.md).
- Restricted replacement of existing files. Hardened malformed string handling and partial baseline comparisons. Excluded direct environment changes and protected timeout callbacks from two heuristics.

Use the same root and settings for comparisons. See [known limitations](KNOWN_LIMITATIONS.md) before enabling a required gate. Schema 1 and fingerprints may change before 1.0. Follow Semantic Versioning with separate pre-release tags.
