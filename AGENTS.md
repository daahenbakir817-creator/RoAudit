# Working on RoAudit

Use Python 3.11+ and the standard library at runtime. Run `python -m unittest discover -s tests -v` after installing the working tree. Keep public text in English. Use only original synthetic fixtures. A scan must never execute project code, access the network, embed source in reports or write to project files. Use relative paths. No public release or external outreach without owner approval.

Maintain rule metadata, docs, positive, negative and edge tests together. Preserve deterministic sort order, report schema and exit codes. Record changed behavior in CHANGELOG.md and update HANDOVER.md at checkpoints. Keep private evaluation checkouts and editor state outside this repository.
