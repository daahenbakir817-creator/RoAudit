# Working on RoAudit

Read [PROJECT_STATUS.md](PROJECT_STATUS.md) and [HANDOVER.md](HANDOVER.md) first, then the part of [ARCHITECTURE.md](ARCHITECTURE.md) you need. Build on what exists; do not restart or redo recorded research.

**Hard rules**
- Runtime code uses Python 3.11+ and its standard library. No network access, telemetry or accounts.
- A scan never executes project code, changes project files or includes source in a saved report without explicit opt-in.
- Use only original synthetic code in examples and tests. Never open, copy or test against the owner's other Roblox projects or open Studio places. Keep third-party checkouts outside this repository.
- No credentials, personal data, email addresses or absolute user paths in tracked files.
- Never publish, push, release, post, message or submit anything without the owner's explicit approval right before that action. Ask before downloading, installing software or spending money.
- Never invent results, screenshots, users or adoption. State what was measured and what was not.

**Code**
- Rules use the syntax tree and resolved locals, not text matching. When unsure, stay silent.
- Rules exist in Python and in `plugin/src`. Change both and run `scripts/parity.py`.
- Keep rule metadata, `docs/rules.md` and positive, negative and edge tests together.
- Preserve deterministic order, the report schema and exit codes. Record visible changes in [CHANGELOG.md](CHANGELOG.md).
- Every bug fix gets a regression test that fails without the fix. Log it in [DEVELOPMENT_WORKFLOWS.md](DEVELOPMENT_WORKFLOWS.md).

**Check before finishing**

```sh
python -m pip install -e .
python -m unittest discover -s tests
python scripts/examples.py --check
python scripts/plugin.py --check
```

Without installing, set `PYTHONPATH=src`. Write public text in plain English. Update `PROJECT_STATUS.md` and `HANDOVER.md` at the end of a session.
