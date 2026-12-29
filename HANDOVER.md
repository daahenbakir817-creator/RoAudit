# Handover

For the next maintainer or coding agent. Read [AGENTS.md](AGENTS.md) for the rules and [PROJECT_STATUS.md](PROJECT_STATUS.md) for the state.

## Start here

```sh
git log --oneline
python -m unittest discover -s tests        # with PYTHONPATH=src, or after pip install -e .
python scripts/examples.py --check
python -P -m roaudit scan examples/Harbor
```

On Windows, call the full path of `python.exe` if `python` opens the Microsoft Store.

## Where things are

| Need | Look in |
| --- | --- |
| Structure and design decisions | [ARCHITECTURE.md](ARCHITECTURE.md) |
| How to add a rule, known defects and lessons | [DEVELOPMENT_WORKFLOWS.md](DEVELOPMENT_WORKFLOWS.md) |
| Test levels, results and gaps | [TEST_PLAN.md](TEST_PLAN.md) |
| Pinned public projects and measurements | [BENCHMARKS.md](BENCHMARKS.md) |
| Market research, do not repeat | [RESEARCH.md](RESEARCH.md) |
| Announcement drafts and trial plan | [docs/launch.md](docs/launch.md) |

The untracked `.notes/` folder holds private planning and earlier handover files. It must not be published.

## History

1. A first agent wrote the lexer, parser and research.
2. A second agent added the engine, ten rules, reports, baselines, packaging scripts and field validation.
3. A third pass added nine rules, automatic inputs, the action and `flow.py`, had the result reviewed independently, fixed 16 defects and completed the documentation.

Branch `feat/project-rules` holds all work. `main` still has the second agent's last commit.

## Worth knowing

- `flow.Functions` resolves a name only when one definition in the file is possible. `flow.Guards` decides whether code runs once. Most false alarms are fixed there, not in a rule.
- Changing a rule's source range or message can change fingerprints. Check baseline tests.
- After changing output or the example project, run `scripts/examples.py` and refresh screenshots with `scripts/test_browser.py --capture`.
- Rule IDs are stable. The hundreds digit is the area: 1 performance, 2 resources, 3 Roblox, quality and data, 4 structure, 5 security.
- The Rojo reader handles one project file. Projects that compile to another folder show many unresolved imports.
