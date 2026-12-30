# Handover · 30 December 2026

Continue on `main`. The first public pre-release points to ce8a8dd. Read [AGENTS.md](AGENTS.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md). The working implementation and previous reviews are already integrated. Keep .notes, temporary test checkouts, local runtimes and dist out of Git.

## Completed

Rechecked 141 tests, both browser suites, generated reports and catalog, all Luau sources, engine parity, 17 public checkouts and three synthetic place benchmarks. Refreshed authentic screenshots and verified the Windows ZIP, Python archive and wheel. The plugin model was rebuilt from the same modules tested in Studio. See [test evidence](TEST_PLAN.md) and [release notes](CHANGELOG.md).

## Resume

1. Use a dedicated test place containing only the Harbor fixture. The previous Studio session denied plugin authoring permission. Test the actual plugin toolbar, open-line action, inline warnings and settings across a restart before calling these verified. Never publish a test place to enable tooling.
2. Run the checks in AGENTS.md. Run `python scripts/parity.py --luau PATH_TO_LUAU` and both browser scripts after changes. Use `--capture` only with the bundled example.
3. Build from the repository root using [installation notes](docs/install.md). The candidate files in dist/rc1 include a source archive, Windows ZIP, plugin model, Python archive, wheel and SHA256SUMS.txt. Verify checksums again after any changes.
4. Only the initial GitHub pre-release was approved. Obtain approval for future releases or Creator Store publication. Release only reviewed files. Keep announcement approval separate.

The previous work and history are preserved. [Development workflows](DEVELOPMENT_WORKFLOWS.md) record earlier reviews and the final regression checks.
