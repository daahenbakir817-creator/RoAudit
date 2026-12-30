# Security and privacy

Security fixes target the latest release and the current main branch. Older versions do not have a separate maintenance commitment.

## Report privately

For unexpected file changes, data exposure, unintended code execution, hostile report content or a resource exhaustion issue, use **Security → Report a vulnerability** on the official GitHub repository. Follow [GitHub's private reporting instructions](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).

If that button is unavailable, open a public issue titled **Request a private security contact** with only that sentence. Wait for a maintainer to establish a private channel before sharing technical details. Avoid public reproductions, comments on pull requests and attachments containing private projects.

In private, include the RoAudit version or commit, operating system, Python version, expected and actual behavior, potential impact and the smallest original reproduction you can provide safely. Replace real paths and identifiers. Keep access tokens, credentials, personal information and third-party code out of the report.

Maintainers should acknowledge the report privately, confirm scope on a disposable example, prepare a regression test and fix, then coordinate release timing and credit with the reporter. Publish affected and fixed versions and any practical mitigations. There is no guaranteed response time or bounty.

## Handling scans

- Use a trusted build and limit access to the project and report directories. Treat downloaded reports and configuration like other files from that source.
- Run scans of unfamiliar repositories in an isolated environment with limited permissions and resources. Keep CI jobs read-only and free of release credentials. Never execute scripts provided by the project under review.
- HTML generated with `--include-code` contains source excerpts. Reports can reveal relative paths, module relationships, locations and findings. Review them before sharing, including generated artifacts, baselines, screenshots and CI logs. Prefer a synthetic fixture for public discussion.
- For incorrect advice without a security impact, use the finding issue template.
