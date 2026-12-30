# Project status · 30 December 2026

[0.1.0-rc.1](https://github.com/daahenbakir817-creator/RoAudit/releases/tag/v0.1.0-rc.1) is a public GitHub pre-release based on ce8a8dd. MIT license. Creator Store publication is pending.

- 23 checks in the CLI and Studio engine. The local browser app uses the Python engine.
- Source folders, Rojo settings, place/model files, comparisons, suppression, severity gates, editor annotations and offline reports.
- [141 tests and integration checks](TEST_PLAN.md). [17 public projects](BENCHMARKS.md) with 332 findings and no reported parse failures. No representative precision estimate.
- [Harbor report](docs/example/report.html) and [Studio panel](docs/images/plugin.png) refreshed. The latter uses a test host, not an installed toolbar.
- Local packages in the ignored dist/rc1 folder. Rebuild instructions in [install](docs/install.md).

## Release gates

Verify the installed plugin in a dedicated Studio environment with plugin authoring permission. Check toolbar, editor integration and settings persistence. Obtain separate approval for Creator Store distribution or community outreach. Check hosted CI before promoting a stable release. Real-user trials remain outstanding.
