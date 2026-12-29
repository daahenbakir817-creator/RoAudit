# Release notes

## 0.1.0-rc.1 · Local candidate · 2026-12-29

First review candidate. Python package version `0.1.0rc1`. No public release yet.

- Added ten checks for frame callbacks, resources, queue operations, direct timeout access, scheduler globals, repeated keys, function complexity and import cycles.
- Added deterministic local scans, optional Rojo mappings, TOML policy, explained suppressions, baseline differences and severity gates.
- Added terminal, Markdown, SARIF, JSON and interactive offline HTML outputs with a seven-file example.
- Restricted replacement of existing files. Hardened malformed string handling and partial baseline comparisons. Excluded direct environment changes and protected timeout callbacks from two heuristics.

Use the same root and settings for comparisons. See [known limitations](KNOWN_LIMITATIONS.md) before enabling a required gate. Schema 1 and fingerprints may change before 1.0. Follow Semantic Versioning with separate pre-release tags.
