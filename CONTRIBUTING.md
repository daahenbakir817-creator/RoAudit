# Contribute to RoAudit

A small example of a wrong warning is one of the most useful contributions. You can help without installing Python. Pick a finding from the [rule reference](docs/rules.md), describe what the code does and show a tiny, original example where the advice would be harmful. Use the **Incorrect or missing finding** issue template. For sensitive problems, follow [private reporting](SECURITY.md).

## First local change

Use Python 3.11 or newer. From a checkout, create an isolated environment. The editable install may fetch build tools. Scanning and the unit tests use the Python standard library.

**PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

**Linux and macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
.venv/bin/python -m unittest discover -s tests -v
```

Follow the [quick start](README.md) with the bundled example. Before editing, reproduce the issue and note your interpreter version. See [AGENTS.md](AGENTS.md) for the repository invariants.

Good first contributions have a small, verifiable outcome.

- Read one before/after pair as a beginner. Replace an unexplained term and add one case where the change would be wrong. Check the rendered report as well as the reference.
- Add a negative test that wraps a suspicious-looking call in a long-bracket string or shadows a builtin inside a nested scope. Explain which diagnostic must stay absent.
- Try the HTML report by keyboard at 200% zoom. Report the first control you cannot reach or identify, with browser and viewport size. Use the example project for screenshots.

## Changes to analysis

1. Search for related issues. Describe the developer decision this should improve. For a new rule, discuss one plausible false positive and what evidence would justify enabling it.
2. Start a focused branch. Write a failing regression test with synthetic Luau. Reuse an existing syntax node or extend the parser with dedicated tests. Never run the scanned project.
3. For each rule, keep its ID stable. Include severity, confidence, rationale, limits, effort, before/after examples and positive, negative and edge fixtures. Distinguish a pattern present in code from a runtime consequence.
4. Run all tests. Compare output before and after the change on the same fixtures, including an incomplete scan. For report changes, try dark and light themes, phone and desktop widths and a path containing punctuation. Check that the page still works offline.
5. Update the reference, changelog and examples affected. Describe any baseline, exit-code or schema change in the pull request. List what you could not test.

Keep the diff small and reviewable. Use English in code comments and public documentation. Follow the [code of conduct](CODE_OF_CONDUCT.md). Submit only material you can share under the repository license. Do not copy code from benchmark repositories, upload proprietary examples, share secrets or attach a raw project report. Maintainers may request a smaller fixture, ask for more evidence, narrow a rule or defer a change to preserve existing workflows.
